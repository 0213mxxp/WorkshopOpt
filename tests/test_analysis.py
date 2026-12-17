from dataclasses import replace
import math
import pytest
from workshop_opt.domain import Scenario,Machine,Slot,Node,Edge,Flow,Genome,ValidationError
from workshop_opt.evaluation import Evaluator
from workshop_opt.analysis import SolutionAnalysis


def simple():
    return Scenario(id="hand",width=20,height=10,machines=(Machine("A","A",2,2),Machine("B","B",2,2)),slots=(Slot("S1",1,2,4,4,"a"),Slot("S2",11,2,4,4,"b")),nodes=(Node("a",3,2),Node("b",13,2)),edges=(Edge("ab","a","b",10),),flows=(Flow("A","B",3),Flow("B","A",2)),initial_assignment=("A","B"))


def test_bidirectional_contributions_reconcile_with_shared_load():
    scenario=simple()
    analysis=SolutionAnalysis(scenario,Evaluator(scenario).evaluate(scenario.initial_genome()))
    channel=analysis.channels[0]
    assert channel.edge_id=="ab"
    assert channel.load==5
    assert channel.capacity==10
    assert channel.utilization==0.5
    assert channel.length_m==10
    contributors=analysis.contributors("ab")
    assert [c.source for c in contributors]==["A","B"]
    assert [c.load for c in contributors]==[3,2]
    assert [c.share for c in contributors]==pytest.approx([0.6,0.4])
    assert sum(c.load for c in contributors)==channel.load


def test_fixed_route_scaling_matches_independently_scaled_scenario():
    scenario=simple()
    analysis=SolutionAnalysis(scenario,Evaluator(scenario).evaluate(scenario.initial_genome()))
    projected=analysis.project(demand_factor=2,capacity_factor=1.5)
    changed=replace(scenario,flows=tuple(replace(f,demand=f.demand*2) for f in scenario.flows),edges=tuple(replace(e,capacity=e.capacity*1.5) for e in scenario.edges))
    actual=Evaluator(changed).evaluate(changed.initial_genome())
    assert projected.distance==actual.distance==100
    assert projected.pressure==pytest.approx(actual.pressure)
    assert projected.max_utilization==pytest.approx(2/3)
    assert projected.required_capacity_factor==1
    assert projected.maximum_demand_factor==3
    assert projected.overloaded_edges==0


def test_thresholds_are_relative_to_reference_demands_and_capacities():
    s=replace(simple(),edges=(Edge("ab","a","b",2.5),))
    analysis=SolutionAnalysis(s,Evaluator(s).evaluate(s.initial_genome()))
    base=analysis.project()
    assert base.max_utilization==2
    assert base.required_capacity_factor==2
    assert base.maximum_demand_factor==0.5
    resolved=analysis.project(capacity_factor=2)
    assert resolved.overloaded_edges==0
    assert resolved.pressure==pytest.approx(base.pressure/4)
    assert resolved.distance==base.distance


def test_zero_demand_has_no_finite_demand_ceiling():
    s=replace(simple(),flows=())
    analysis=SolutionAnalysis(s,Evaluator(s).evaluate(s.initial_genome()))
    p=analysis.project()
    assert p.distance==p.pressure==p.max_utilization==p.required_capacity_factor==0
    assert p.maximum_demand_factor is None
    assert analysis.contributors("ab")==()


@pytest.mark.parametrize("kwargs",[dict(demand_factor=-1),dict(demand_factor=True),dict(demand_factor=float("nan")),dict(capacity_factor=0),dict(capacity_factor=float("inf")),dict(target_utilization=0),dict(target_utilization=1.1)])
def test_invalid_scaling_parameters_rejected(kwargs):
    s=simple()
    analysis=SolutionAnalysis(s,Evaluator(s).evaluate(s.initial_genome()))
    with pytest.raises(ValidationError):
        analysis.project(**kwargs)


def test_diagnostics_reject_mismatched_result_and_unknown_edge():
    s=simple()
    ev=Evaluator(s).evaluate(s.initial_genome())
    with pytest.raises(ValidationError):
        SolutionAnalysis(s,replace(ev,edge_loads=(999,)))
    with pytest.raises(ValidationError):
        SolutionAnalysis(s,ev).contributors("missing")



def test_empty_network_and_numeric_ceiling_do_not_export_infinity():
    from workshop_opt.scenarios import generate_scenario
    s=replace(generate_scenario(1),edges=())
    a=SolutionAnalysis(s,Evaluator(s).evaluate(s.initial_genome()))
    assert a.channels==()
    assert a.project().maximum_demand_factor is None
    tiny=replace(simple(),flows=(Flow("A","B",1e-320),))
    projected=SolutionAnalysis(tiny,Evaluator(tiny).evaluate(tiny.initial_genome())).project()
    assert projected.maximum_demand_factor is None
    assert projected.demand_ceiling_status=="beyond_float_range"



def test_projection_pressure_does_not_underflow_before_scaled_utilization():
    s=replace(simple(),edges=(Edge("ab","a","b",1e-6),),flows=(Flow("A","B",1e9),))
    a=SolutionAnalysis(s,Evaluator(s).evaluate(s.initial_genome()))
    projected=a.project(demand_factor=1e-170)
    assert projected.edge_utilizations==(1e-155,)
    assert projected.pressure>0
    assert projected.pressure==sum(u*u for u in projected.edge_utilizations)


def test_projection_recovers_pressure_when_reference_square_underflowed():
    s=replace(simple(),flows=(Flow("A","B",1e-169),))
    a=SolutionAnalysis(s,Evaluator(s).evaluate(s.initial_genome()))
    assert a.evaluation.pressure==0
    projected=a.project(demand_factor=1e10)
    assert projected.pressure>0
    assert projected.pressure==sum(u*u for u in projected.edge_utilizations)


def test_api_scaling_domain_is_not_the_ui_slider_range():
    s=simple()
    a=SolutionAnalysis(s,Evaluator(s).evaluate(s.initial_genome()))
    assert a.project(demand_factor=11).distance==550
    assert a.project(demand_factor=11).pressure==30.25
    assert a.project(capacity_factor=0.001).pressure==250000
    assert a.project(capacity_factor=0.001).max_utilization==500


@pytest.mark.parametrize("kwargs",[dict(demand_factor=1e308),dict(capacity_factor=1e308),dict(capacity_factor=5e-324)])
def test_nonrepresentable_primary_projection_quantities_raise_explicit_error(kwargs):
    s=simple()
    a=SolutionAnalysis(s,Evaluator(s).evaluate(s.initial_genome()))
    with pytest.raises(ValidationError):
        a.project(**kwargs)
