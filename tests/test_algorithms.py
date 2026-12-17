from dataclasses import replace
import pytest
from workshop_opt.scenarios import generate_scenario
from workshop_opt.domain import Genome, Machine, ValidationError
from workshop_opt.evaluation import Evaluator
from workshop_opt.algorithms import optimize, enumerate_reference
from workshop_opt.algorithms.common import dominates, hypervolume_2d


@pytest.mark.parametrize("algorithm", ["sa","ga","nsga2"])
def test_budget_reproducibility_and_valid_output(algorithm):
    s = generate_scenario(6,True,42)
    first = optimize(s,algorithm,seed=9,budget=45,population=12)
    second = optimize(s,algorithm,seed=9,budget=45,population=12)
    assert first.evaluations == second.evaluations == 45
    assert first.best == second.best
    assert first.best_score <= first.baseline_score + 1e-12
    for ev in first.pareto:
        assert sorted(ev.genome.order) == list(range(6))
        assert all(not dominates(other.objectives,ev.objectives) for other in first.pareto)
    assert len(first.history) == 45


def test_tiny_budget_and_zero_flow_terminate():
    s = generate_scenario(1,False,0)
    result = optimize(s,"nsga2",budget=1,population=40)
    assert result.evaluations == 1
    assert result.best.distance == result.best.pressure == 0
    for algorithm in ["sa","ga","nsga2"]:
        assert optimize(generate_scenario(6),algorithm,budget=2).evaluations == 2


def test_exact_reference_and_hypervolume_hand_example():
    assert hypervolume_2d([(1,3),(2,2),(3,1)],(4,4)) == pytest.approx(6)
    assert not dominates((1,1),(1,1))
    s = generate_scenario(1)
    exact = enumerate_reference(s)
    assert len(exact) == 1
    assert exact[0].objectives == (0,0)
    with pytest.raises(ValidationError):
        enumerate_reference(generate_scenario(12))


def test_dimension_constraints_remain_feasible():
    s = generate_scenario(6)
    # Only one compatible slot for the widest machine.
    slots = tuple(replace(slot,width=4.0 if i else 6.0) for i,slot in enumerate(s.slots))
    machines = tuple(replace(m,width=5.0 if i == 0 else 3.0,height=3.0) for i,m in enumerate(s.machines))
    s = replace(s,machines=machines,slots=slots,initial_assignment=tuple(m.id for m in machines))
    for algorithm in ["sa","ga","nsga2"]:
        result = optimize(s,algorithm,budget=40,population=8)
        for ev in [result.best,*result.pareto]:
            assert ev.genome.order[0] == 0


def test_invalid_search_parameters_rejected():
    for kwargs in [dict(budget=0),dict(population=1),dict(weight=1.1),dict(mutation_rate=-1),dict(seed=-1)]:
        with pytest.raises(ValidationError):
            optimize(generate_scenario(6),"ga",**kwargs)
