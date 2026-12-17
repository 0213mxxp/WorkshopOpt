"""Compare cut witnesses with independently enumerated whole-task choices."""
from dataclasses import replace
from itertools import product
import csv
import hashlib
from statistics import median
import io
import json
from pathlib import Path
import zipfile

import pytest

from test_model import tiny
from test_reroute import detour
from workshop_opt.capacity_bounds import capacity_bound
from workshop_opt.domain import Edge, Flow, Genome, ValidationError
from workshop_opt.reroute import reroute
from workshop_opt.reroute_artifacts import reroute_zip, verify_reroute
from workshop_opt.scenarios import generate_scenario


def test_exhaustive_triangle_routes_bound_both_metrics():
    # Each OD independently chooses the direct edge or the two-edge detour.
    base = detour()
    for q, r, direct, first, last in product((1, 3, 6), repeat=5):
        caps = (direct, first, last)
        s = replace(base, edges=tuple(replace(e, capacity=c) for e, c in zip(base.edges, caps)),
                    flows=(Flow('A', 'B', q), Flow('B', 'A', r)))
        bound = capacity_bound(s, s.initial_genome())
        for x, y in product((0, 1), repeat=2):
            via = x*q + y*r
            loads = (q+r-via, via, via)
            assert bound.excess_floor <= sum(max(0, a-b) for a, b in zip(loads, caps))
            assert bound.peak_floor <= max(a/b for a, b in zip(loads, caps))


def test_shared_capacity_and_overlapping_partitions_count_once():
    s = replace(tiny(), edges=(Edge('ab', 'a', 'b', 4),))
    result = reroute(s, s.initial_genome(), budget=1)
    assert result.status == 'budget_exhausted'
    assert result.feasibility == 'proven_infeasible'
    assert result.bound.excess_floor == 1 and result.bound.peak_floor == 1.25
    assert len(result.bound.disjoint_witnesses) == 1


def test_indivisible_demand_even_when_aggregate_capacity_suffices():
    s = replace(detour(), flows=(Flow('A', 'B', 7),))
    result = reroute(s, s.initial_genome())
    assert result.bound.peak_witness.capacity == 9
    assert result.bound.peak_floor == 7/5
    assert result.bound.excess_floor == 2
    assert result.feasibility == 'proven_infeasible'


def test_inconclusive_cuts_do_not_certify_feasibility_or_infeasibility():
    s = replace(detour(), flows=(Flow('A', 'B', 4.5), Flow('B', 'A', 4.5)))
    result = reroute(s, s.initial_genome())
    assert result.bound.peak_floor == 1 and result.bound.excess_floor == 0
    assert result.best.overloaded_edges and result.feasibility == 'undetermined'


def test_empty_network_and_threshold():
    s = replace(tiny(), edges=(), flows=())
    result = reroute(s, s.initial_genome())
    assert result.bound.peak_witness is None and result.feasibility == 'capacity_met'
    near = replace(tiny(), flows=(Flow('A', 'B', 10 + 1e-12),))
    assert not capacity_bound(near, near.initial_genome()).disproves_feasibility


def test_uses_selected_layout_and_disjoint_edges():
    s = generate_scenario(12, True, 42)
    original = capacity_bound(s, s.initial_genome())
    assert original.excess_floor == 90
    assert [c.excess_floor for c in original.disjoint_witnesses] == [49, 41]
    assert original.excess_floor != capacity_bound(s, Genome(tuple(range(12)))).excess_floor
    edges = [e for c in original.disjoint_witnesses for e in c.edges]
    assert len(set(edges)) == len(edges)


@pytest.mark.parametrize('label, expected', [('fixed', 90), ('relocated', 58)])
def test_demonstration_reaches_its_own_lower_bound(label, expected):
    path = Path(__file__).resolve().parents[1]/'outputs/reroute'/f'{label}-reroute.zip'
    proof = verify_reroute(path)
    with zipfile.ZipFile(path) as z:
        best = json.loads(z.read('result.json'))['best']
    assert proof['excess_floor'] == best['excess_tasks'] == expected
    assert best['max_utilization'] > proof['peak_floor'] > 1


def test_paired_study_denominators_and_independent_medians():
    folder = Path(__file__).resolve().parents[1]/'outputs/reroute'
    with (folder/'paired.csv').open(encoding='utf-8-sig') as stream:
        rows = list(csv.DictReader(stream))
    stats = json.loads((folder/'study.json').read_bytes())['paired']
    assert len(rows) == len({r['input_sha256'] for r in rows}) == stats['pairs'] == 180
    assert {(int(r['seed']), int(r['machines']), r['bottleneck']) for r in rows} == set(
        product(range(1001, 1031), (6, 12, 20), ('True', 'False')))
    active = [r for r in rows if float(r['before_excess_tasks']) > 0]
    assert len(active) == stats['initially_overloaded'] == 117
    assert stats['repaired'] == sum(float(r['after_excess_tasks']) == 0 for r in active)
    assert stats['proven_infeasible'] == sum(float(r['peak_floor']) > 1 for r in active)
    assert all(float(r['excess_floor']) <= float(r['after_excess_tasks']) for r in active)
    for metric, field in [('distance', 'median_distance_change_pct'), ('excess_tasks', 'median_excess_change_pct')]:
        ratios = [float(r['after_' + metric])/float(r['before_' + metric]) for r in active]
        assert stats[field] == pytest.approx(100 * (median(ratios) - 1))


def test_even_rehashed_fabricated_proof_is_rejected():
    s = tiny()
    with zipfile.ZipFile(io.BytesIO(reroute_zip(s, s.initial_genome()))) as z:
        data = {name: z.read(name) for name in z.namelist()}
    result = json.loads(data['result.json'])
    result['bound']['excess_floor'] = 30
    data['result.json'] = json.dumps(result, ensure_ascii=False, indent=2).encode()
    manifest = json.loads(data['reroute.json'])
    manifest['file_sha256']['result.json'] = hashlib.sha256(data['result.json']).hexdigest()
    data['reroute.json'] = json.dumps(manifest).encode()
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, 'w') as z:
        for name, content in data.items():
            z.writestr(name, content)
    with pytest.raises(ValidationError, match='重放'):
        verify_reroute(raw.getvalue())
