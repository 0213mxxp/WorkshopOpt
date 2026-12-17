from dataclasses import replace

import pytest

from test_model import tiny
from workshop_opt.domain import Edge, Flow, Node, ValidationError
from workshop_opt.reroute import reroute


def detour():
    return replace(
        tiny(),
        nodes=tiny().nodes + (Node('c', 8, 0),),
        edges=(Edge('ab', 'a', 'b', 5), Edge('ac', 'a', 'c', 4), Edge('cb', 'c', 'b', 4)),
        flows=(Flow('A', 'B', 4), Flow('B', 'A', 3)),
    )


def test_detour_frees_shared_bidirectional_capacity_without_moving_machines():
    s = detour()
    result = reroute(s, s.initial_genome(), budget=12)
    assert result.status == 'capacity_met'
    assert result.baseline.edge_loads == (7, 0, 0)
    assert result.best.genome == s.initial_genome()
    assert result.best.edge_loads in ((4, 3, 3), (3, 4, 4))
    assert result.best.distance > result.baseline.distance
    assert result.best.excess_tasks == 0
    assert len(result.changed_routes) == 1
    assert result == reroute(s, s.initial_genome(), budget=12)


def test_failed_search_is_not_an_infeasibility_proof():
    s = replace(tiny(), edges=(Edge('ab', 'a', 'b', 4),))
    result = reroute(s, s.initial_genome(), budget=20)
    assert result.status == 'no_local_improvement'
    assert result.best == result.baseline
    assert result.best.excess_tasks == 1
    assert result.attempts <= result.budget


def test_budget_counts_each_path_attempt():
    s = replace(tiny(), edges=(Edge('ab', 'a', 'b', 4),))
    result = reroute(s, s.initial_genome(), budget=1)
    assert result.status == 'budget_exhausted'
    assert result.attempts == 1


@pytest.mark.parametrize('budget', [False, 0, -1, 2.0, 501])
def test_budget_validation(budget):
    with pytest.raises(ValidationError):
        reroute(tiny(), tiny().initial_genome(), budget=budget)


def test_feasible_and_empty_inputs_do_not_search():
    for s in (tiny(), replace(tiny(), flows=(), edges=())):
        result = reroute(s, s.initial_genome())
        assert result.status == 'capacity_met'
        assert result.attempts == 0
        assert result.best == result.baseline


def test_partial_improvement_can_leave_overload_and_does_not_split_demand():
    s = replace(detour(), flows=(Flow('A', 'B', 6), Flow('B', 'A', 4)))
    result = reroute(s, s.initial_genome())
    assert result.best.excess_tasks < result.baseline.excess_tasks
    assert result.best.overloaded_edges == 1
    assert result.status != 'capacity_met'
    assert [(r.source, r.target, r.demand) for r in result.best.routes] == [
        (r.source, r.target, r.demand) for r in result.baseline.routes
    ]
