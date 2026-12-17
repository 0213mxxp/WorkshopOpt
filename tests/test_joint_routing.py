from dataclasses import replace
from itertools import product
import json
from pathlib import Path

import pytest

from test_model import tiny
from test_reroute import detour
from workshop_opt.domain import Flow, ValidationError
from workshop_opt.joint_routing import capacity_threshold, joint_routing
from workshop_opt.scenarios import generate_scenario


def test_exact_minimum_matches_all_whole_task_choices_on_triangles():
    s = detour()
    for q, r, direct, first, last in product((1, 3, 6), repeat=5):
        caps = (direct, first, last)
        case = replace(s, edges=tuple(replace(e, capacity=c) for e, c in zip(s.edges, caps)),
                       flows=(Flow('A', 'B', q), Flow('B', 'A', r)))
        increments = []
        for x, y in product((0, 1), repeat=2):
            via = q*x + r*y
            increments.append(max(0, q+r-via-direct, via-first, via-last))
        assert capacity_threshold(case, case.initial_genome())['minimum'] == min(increments)


@pytest.mark.parametrize('seed, minimum', [(1003, 5), (1008, 7), (1014, 11)])
def test_replay_adjacent_thresholds_and_check_witness_independently(seed, minimum):
    s = generate_scenario(6, True, seed)
    folder = Path(__file__).resolve().parents[1] / 'outputs/joint'
    saved = json.loads((folder / f'{s.id}-{seed}.json').read_bytes())
    result = capacity_threshold(s, s.initial_genome())
    assert saved == json.loads(json.dumps(dict(seed=seed, scenario=s.as_dict(), **result)))
    assert result['minimum'] == minimum
    decisions = {p['increment']: p['status'] for p in result['probes']}
    assert decisions[0] == decisions[minimum-1] == 'proven_infeasible'
    assert decisions[minimum] == 'capacity_met'
    sol = saved['solution']
    access = dict(zip(s.initial_assignment, (slot.access_node for slot in s.slots)))
    edges = {e.id: e for e in s.edges}
    loads = {e: 0 for e in edges}
    tasks = {(f.source, f.target): f.demand for f in s.flows if f.demand}
    for route in sol['routes']:
        a, b = route['source'], route['target']
        assert tasks.pop((a, b)) == route['demand']
        nodes = route['nodes']
        assert (nodes[0], nodes[-1]) == (access[a], access[b])
        assert len(set(nodes)) == len(nodes) == len(route['edges']) + 1
        for u, v, key in zip(nodes, nodes[1:], route['edges']):
            assert {u, v} == {edges[key].source, edges[key].target}
            loads[key] += route['demand']
    assert not tasks
    assert list(loads.values()) == sol['edge_loads']
    assert max(loads[e.id] - e.capacity for e in s.edges) == minimum


def test_unknown_is_not_infeasibility_and_cannot_set_a_minimum():
    s = detour()
    report = capacity_threshold(s, s.initial_genome(), budget=1)
    assert report['reason'] == 'budget_exhausted'
    assert report['infeasible_through'] is report['minimum'] is report['feasible_at'] is None
    partial = replace(s, flows=(Flow('A', 'B', 4.5),))
    assert joint_routing(partial, partial.initial_genome()).reason == 'non_integral'
    large = generate_scenario(12, True)
    assert joint_routing(large, large.initial_genome()).reason == 'size_limit'


def test_above_limit_does_not_claim_a_minimum():
    s = replace(tiny(), flows=(Flow('A', 'B', 15),))
    report = capacity_threshold(s, s.initial_genome(), limit=4)
    assert report['reason'] == 'above_limit' and report['minimum'] is None
    assert report['infeasible_through'] == 4
    assert report['probes'][0]['reason'] == 'no_path'


def test_early_exit_on_empty_or_feasible_networks():
    for s in (replace(tiny(), edges=(), flows=()), detour()):
        report = capacity_threshold(s, s.initial_genome(), limit=0)
        assert report['minimum'] == 0 and report['solution']['overloaded_edges'] == 0
        assert len(report['probes']) == 1


@pytest.mark.parametrize('args', [dict(limit=-1), dict(limit=True), dict(limit=65), dict(budget=0)])
def test_reject_invalid_limits(args):
    with pytest.raises(ValidationError):
        capacity_threshold(tiny(), tiny().initial_genome(), **args)


def test_joint_workbench_runs_and_hides_stale_result():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1]/'app.py'), default_timeout=30).run()
    app.selectbox(key='machine_count').select(6).run()
    app.button(key='analysis_reroute_run').click().run()
    app.button(key='analysis_reroute_joint_run').click().run()
    assert not app.exception
    report = app.session_state['analysis_reroute_joint'][1]
    assert report['probes'][0]['status'] == 'proven_infeasible'
    app.selectbox(key='machine_count').select(12).run()
    assert not any(b.key == 'analysis_reroute_joint_run' for b in app.button)
