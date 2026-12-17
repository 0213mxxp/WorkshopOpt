"""Revisit unresolved fixed-layout cases without changing the original study."""
import argparse
import csv
from pathlib import Path

from workshop_opt.artifacts import _csv, _json
from workshop_opt.joint_routing import capacity_threshold
from workshop_opt.reroute import reroute
from workshop_opt.scenarios import generate_scenario

ROOT = Path(__file__).resolve().parents[1]


def reports(root):
    with (root / 'outputs/reroute/paired.csv').open(encoding='utf-8-sig') as stream:
        rows = [row for row in csv.DictReader(stream) if row['feasibility'] == 'undetermined']
    results, summary = {}, []
    for row in rows:
        seed, size = int(row['seed']), int(row['machines'])
        scenario = generate_scenario(size, row['bottleneck'] == 'True', seed)
        genome = scenario.initial_genome()
        original = reroute(scenario, genome)
        report = capacity_threshold(scenario, genome)
        if original.feasibility != 'undetermined' or report['input_sha256'] != row['input_sha256']:
            raise ValueError(f'Unmatched base case {seed}')
        name = f'{scenario.id}-{seed}.json'
        if name in results:
            raise ValueError(f'Duplicate case {name}')
        results[name] = _json(dict(seed=seed, scenario=scenario.as_dict(), **report))
        first = report['probes'][0]
        summary.append(dict(seed=seed, machines=size, report=name,
                            local_excess=original.best.excess_tasks, original_status=first['status'],
                            path_steps=first['path_steps'], trials=first['trials'],
                            minimum=report['minimum'], reason=report['reason'],
                            feasible_at=report['feasible_at'], infeasible_through=report['infeasible_through']))
    if not summary:
        raise ValueError('No unresolved inputs in paired.csv')
    results['summary.csv'] = _csv(summary, list(summary[0]))
    return results


def verify_joint(folder, root=ROOT):
    expected = reports(root)
    if set(f.name for f in folder.iterdir()) != set(expected):
        raise ValueError('Joint study file list mismatch')
    for name, raw in expected.items():
        if (folder / name).read_bytes() != raw:
            raise ValueError(f'Joint replay mismatch in {name}')
    return len(expected) - 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--out', type=Path)
    mode.add_argument('--verify', type=Path)
    args = parser.parse_args()
    if args.verify:
        print(f'Validated {verify_joint(args.verify)} cases')
    else:
        artifacts = reports(ROOT)
        args.out.mkdir(parents=True, exist_ok=False)
        for name, raw in artifacts.items():
            (args.out / name).write_bytes(raw)
        print(artifacts['summary.csv'].decode('utf-8-sig'))
