from itertools import permutations,islice
import pytest
from workshop_opt.domain import Genome,ValidationError
from workshop_opt.scenarios import generate_scenario
from workshop_opt.evaluation import Evaluator
from workshop_opt.algorithms import optimize


def test_bounded_cache_eviction_preserves_evaluation():
    scenario=generate_scenario(6,True)
    bounded=Evaluator(scenario,cache_size=2)
    uncached=Evaluator(scenario,cache_size=0)
    genomes=[Genome(tuple(order),i%5) for i,order in enumerate(islice(permutations(range(6)),12))]
    expected=[uncached.evaluate(g) for g in genomes]
    for genome,value in zip(genomes,expected):
        assert bounded.evaluate(genome)==value
        assert len(bounded.cache)<=2
    assert bounded.evaluate(genomes[0])==expected[0]
    assert len(uncached.cache)==0


@pytest.mark.parametrize("size",[-1,True,1.5])
def test_invalid_cache_policy_rejected(size):
    with pytest.raises(ValidationError):
        Evaluator(generate_scenario(6),cache_size=size)


def test_cache_policy_does_not_change_search_history(monkeypatch):
    import workshop_opt.algorithms.common as common
    scenario=generate_scenario(6,True)
    monkeypatch.setattr(common,"Evaluator",lambda s:Evaluator(s,cache_size=None))
    reference=optimize(scenario,"nsga2",seed=4,budget=300,population=20)
    monkeypatch.setattr(common,"Evaluator",lambda s:Evaluator(s,cache_size=0))
    actual=optimize(scenario,"nsga2",seed=4,budget=300,population=20)
    assert reference.best==actual.best
    assert reference.pareto==actual.pareto
    assert reference.history==actual.history
    assert reference.evaluations==actual.evaluations==300
