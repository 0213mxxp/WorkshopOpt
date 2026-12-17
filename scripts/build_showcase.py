"""Render a portable, offline interview demo from the verified study artifacts."""
import json
from pathlib import Path
import zipfile

from workshop_opt.io import load_scenario, scenario_hash
from workshop_opt.reroute_artifacts import verify_reroute

ROOT = Path(__file__).resolve().parents[1]


def render(root=ROOT):
    folder = root / 'outputs/reroute'
    study = json.loads((folder / 'study.json').read_bytes())
    cases = []
    for label in ('fixed', 'relocated'):
        archive = folder / f'{label}-reroute.zip'
        proof = verify_reroute(archive)
        if not (proof['engine_matches'] and proof['reroute_source_matches']):
            raise ValueError('Study requires a fresh reroute replay')
        with zipfile.ZipFile(archive) as z:
            s = load_scenario(z.read('scenario.zip'))
            result = json.loads(z.read('result.json'))
        if scenario_hash(s) != study['input_sha256']:
            raise ValueError('Comparison scenarios differ')
        for side in ('baseline', 'best'):
            row = result[side]
            cases.append(dict(order=[s.machines[m].id for m in row['genome']['order']],
                              loads=row['edge_loads'], peak=row['max_utilization'],
                              distance=row['distance'], excess=row['excess_tasks'],
                              count=row['overloaded_edges'], bound=result['bound']))
    joint = []
    for path in sorted((root / 'outputs/joint').glob('*.json')):
        report = json.loads(path.read_bytes())
        if report['minimum'] is None or report['probes'][0]['status'] != 'proven_infeasible':
            raise ValueError(f'Expected a proven positive threshold for {path.name}')
        joint.append(dict(seed=report['seed'], minimum=report['minimum'],
                          edges=report['scenario']['edges'], loads=report['solution']['edge_loads'],
                          routes=report['solution']['routes'], trials=report['probes'][0]['trials']))
    if len(joint) != study['paired']['undetermined']:
        raise ValueError('Joint study is incomplete')
    data = dict(cases=cases, scenario=s.as_dict(), paired=study['paired'], joint=joint)
    template = (root / 'scripts/showcase.html').read_text(encoding='utf-8')
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False).replace('<', r'\u003c')
    return template.replace('/*STUDY*/null', payload).encode('utf-8')


if __name__ == '__main__':
    (ROOT / 'WorkshopOpt.html').write_bytes(render())
