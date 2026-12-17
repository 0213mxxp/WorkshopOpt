"""Generate or replay the four-way comparison, six examples and 180 paired cases."""
import argparse
from statistics import median
from tempfile import TemporaryDirectory
import json
import zipfile
from pathlib import Path

from workshop_opt.artifacts import _csv, _json, _load_json, engine_hash
from workshop_opt.io import load_scenario, scenario_hash
from workshop_opt.planning_artifacts import verify_plan
from workshop_opt.reroute import reroute
from workshop_opt.reroute_artifacts import METRICS, _bundle, metric_row, reroute_hash, verify_reroute
from workshop_opt.result_validation import read_genome
from workshop_opt.scenarios import generate_scenario

ROOT = Path(__file__).resolve().parents[1]
BUDGET = 100


def paired_study():
    """Pair each original routing with its repair on exactly the same input."""
    rows = []
    for seed in range(1001, 1031):
        for n in (6, 12, 20):
            for bottleneck in (False, True):
                s = generate_scenario(n, bottleneck, seed)
                r = reroute(s, s.initial_genome(), budget=BUDGET)
                rows.append(dict(seed=seed, machines=n, bottleneck=bottleneck,
                                 input_sha256=scenario_hash(s), attempts=r.attempts,
                                 changed_routes=len(r.changed_routes), stop=r.status,
                                 feasibility=r.feasibility, peak_floor=r.bound.peak_floor,
                                 excess_floor=r.bound.excess_floor,
                                 **{f'{side}_{k}': getattr(ev, k) for side, ev in
                                    [('before', r.baseline), ('after', r.best)] for k in METRICS}))
    return rows


def summarize(rows):
    active = [row for row in rows if row['before_overloaded_edges']]

    def change(key):
        return median(100 * (r['after_' + key] / r['before_' + key] - 1) for r in active) if active else None

    return dict(pairs=len(rows), initially_overloaded=len(active),
                improved=sum(r['after_excess_tasks'] < r['before_excess_tasks'] for r in active),
                repaired=sum(r['feasibility'] == 'capacity_met' for r in active),
                proven_infeasible=sum(r['feasibility'] == 'proven_infeasible' for r in active),
                undetermined=sum(r['feasibility'] == 'undetermined' for r in active),
                at_positive_floor=sum(r['after_excess_tasks'] == r['excess_floor'] > 0 for r in active),
                median_excess_change_pct=change('excess_tasks'), median_distance_change_pct=change('distance'),
                longer_routes=sum(r['after_distance'] > r['before_distance'] for r in active),
                more_overloaded_edges=sum(r['after_overloaded_edges'] > r['before_overloaded_edges'] for r in active))


def generate(output, *, root=ROOT):
    source = root / 'outputs/replanning-demo'
    proof = verify_plan(source)
    if not (proof['engine_matches'] and proof['planning_source_matches']):
        raise ValueError('The demonstration plan must match the current original/planning engines')
    s = load_scenario(source / 'scenario.zip')
    data = _load_json(source / 'result.json')
    ref = read_genome(data['baseline']['genome'], s)
    planned = read_genome(data['best']['genome'], s)
    rows = []
    artifacts = {}
    for label, genome in [('fixed', ref), ('relocated', planned)]:
        r = reroute(s, genome, budget=BUDGET)
        moved = sum(before != after for before, after in zip(ref.order, genome.order))
        rows.extend([
            dict(metric_row(label + '_original_routes', r.baseline), moved_machines=moved,
                 changed_routes=0, attempts=0, status='capacity_met' if not r.baseline.overloaded_edges else 'overloaded'),
            dict(metric_row(label + '_rerouted', r.best), moved_machines=moved,
                 changed_routes=len(r.changed_routes), attempts=r.attempts, status=r.status),
        ])
        name = label + '-reroute.zip'
        raw = _bundle(s, r)
        check = verify_reroute(raw)
        if not (check['valid'] and check['engine_matches'] and check['reroute_source_matches']):
            raise ValueError('Reroute replay failed')
        artifacts[name] = raw
    fields = ['strategy', 'moved_machines', *METRICS, 'changed_routes', 'attempts', 'status']
    artifacts['comparison.csv'] = _csv(rows, fields)
    synthetic = []
    for n in (6, 12, 20):
        for bottleneck in (False, True):
            scenario = generate_scenario(n, bottleneck, 42)
            r = reroute(scenario, scenario.initial_genome(), budget=BUDGET)
            synthetic.append(dict(scenario=scenario.id, input_sha256=scenario_hash(scenario), status=r.status,
                                  attempts=r.attempts, changed_routes=len(r.changed_routes),
                                  **{f'{side}_{k}': getattr(ev, k) for side, ev in
                                     [('before', r.baseline), ('after', r.best)] for k in METRICS}))
    artifacts['synthetic.csv'] = _csv(synthetic, list(synthetic[0]))
    paired = paired_study()
    artifacts['paired.csv'] = _csv(paired, list(paired[0]))
    artifacts['study.json'] = _json(dict(
        data_source='synthetic', paired=summarize(paired), seed_range=[1001, 1030],
        by_capacity={label: summarize([r for r in paired if r['bottleneck'] == flag])
                     for label, flag in [('normal', False), ('bottleneck', True)]}, input_sha256=scenario_hash(s), engine_sha256=engine_hash(),
        reroute_sha256=reroute_hash(), planning_seed=data['seed'], planning_budget=data['budget'],
        reroute_budget=BUDGET, synthetic_seed=42, cases=len(synthetic),
        successful_repairs=sum(r['status'] == 'capacity_met' and r['changed_routes'] > 0 for r in synthetic),
        already_within_capacity=sum(r['status'] == 'capacity_met' and r['attempts'] == 0 for r in synthetic),
    ))
    output.mkdir(parents=True, exist_ok=False)
    for name, raw in artifacts.items():
        (output / name).write_bytes(raw)
    print(f'Generated comparison, {len(synthetic)} examples and {len(paired)} pairs in {output}')


def verify_study(folder, *, root=ROOT):
    # Compare replayed content, ignoring ZIP timestamps and host library metadata.
    with TemporaryDirectory() as tmp:
        expected = Path(tmp) / 'expected'
        generate(expected, root=root)
        for file in expected.iterdir():
            actual = folder / file.name
            if file.suffix == '.zip':
                proof = verify_reroute(actual)
                if not (proof['engine_matches'] and proof['reroute_source_matches']):
                    raise ValueError(f'Stale engine in {file.name}')
                with zipfile.ZipFile(actual) as a, zipfile.ZipFile(file) as b:
                    observed = json.loads(a.read('reroute.json'))
                    reference = json.loads(b.read('reroute.json'))
                    fields = ('input_sha256', 'genome', 'budget', 'schema_version')
                    if any(observed[key] != reference[key] for key in fields) or a.read('result.json') != b.read('result.json'):
                        raise ValueError(f'Incorrect scenario or layout in {file.name}')
            elif actual.read_bytes() != file.read_bytes():
                raise ValueError(f'Replay mismatch in {file.name}')
    return json.loads((folder / 'study.json').read_bytes())['paired']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--out', type=Path)
    mode.add_argument('--verify', type=Path)
    args = parser.parse_args()
    if args.verify:
        print(json.dumps(verify_study(args.verify), indent=2))
    else:
        generate(args.out)
