import pytest
from workshop_opt.domain import ValidationError
from workshop_opt.io import scenario_hash
from workshop_opt.scenarios import generate_scenario
from workshop_opt.robustness import validate_config,perturb_scenario,shock_seed,summary_rows


def config():
    return dict(generation_seeds=[101],development_seeds=[42],sizes=[6],solver_seeds=[7],budget=20,samples=3,fraction=.2,shock_seed=73)


def test_paired_shocks_are_reproducible_and_do_not_edit_input():
    base=generate_scenario(6,True,101)
    original=scenario_hash(base)
    seed=shock_seed(config(),101,6,True,0)
    a=perturb_scenario(base,seed,.2)
    b=perturb_scenario(base,seed,.2)
    assert scenario_hash(a)==scenario_hash(b)
    assert scenario_hash(base)==original
    assert all(.8<=f.demand/g.demand<=1.2 for f,g in zip(a.flows,base.flows) if g.demand)
    assert seed!=shock_seed(config(),101,6,True,1)


@pytest.mark.parametrize('override',[{'generation_seeds':[42]},{'generation_seeds':[101,101]},{'fraction':float('nan')},{'samples':True},{'budget':0},{'sizes':[40]},{'oops':1}])
def test_invalid_or_development_leaking_configs_rejected(override):
    with pytest.raises(ValidationError):
        validate_config(dict(config(),**override))


def test_summary_counts_runs_separately_from_correlated_shocks():
    rows=[dict(size=6,bottleneck=True,algorithm='nsga2',generation_seed=101,run_id='a',score=x,max_utilization=x) for x in [1.,2.,3.]]
    summary=summary_rows(rows)[0]
    assert summary['nominal_runs']==1
    assert summary['perturbation_rows']==3
    assert summary['mean_score']==2
    assert summary['p90_score']==pytest.approx(2.8)
    assert summary['over_capacity_fraction']==pytest.approx(2/3)
