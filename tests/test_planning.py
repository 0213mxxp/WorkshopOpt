from dataclasses import replace
import pytest
from workshop_opt.domain import Genome, ValidationError
from workshop_opt.io import scenario_hash
from workshop_opt.scenarios import generate_scenario
from workshop_opt.planning import prepare_plan
from workshop_opt.planning_search import optimize_plan


def test_edits_are_absolute_and_do_not_modify_source():
    source=generate_scenario(6,True,42)
    original=scenario_hash(source)
    flow=source.flows[0]
    edge=source.edges[0]
    problem=prepare_plan(source,dict(flows=[dict(source=flow.source,target=flow.target,demand=31)],capacities=[dict(edge_id=edge.id,capacity=7)]))
    assert scenario_hash(source)==original
    assert next(f.demand for f in problem.scenario.flows if (f.source,f.target)==(flow.source,flow.target))==31
    assert problem.scenario.edges[0].capacity==7
    assert problem.scenario.data_source=='synthetic'


@pytest.mark.parametrize('change',[
    {'unknown':1},{'max_moves':True},{'max_moves':-1},{'max_moves':7},
    {'locked_machines':['unknown']},{'locked_machines':['M01','M01']},
    {'closed_edges':['unknown']},{'reference_alpha':True},
    {'flows':[{'source':'M01','target':'M02','demand':float('nan')}]},
    {'flows':[{'source':'M01','target':'M02','demand':1}]*2},
    {'capacities':[{'edge_id':'unknown','capacity':2}]},
])
def test_invalid_requests_rejected(change):
    with pytest.raises(ValidationError):
        prepare_plan(generate_scenario(6),change)


def test_closed_channel_diagnoses_disconnection_and_preserves_source():
    source=generate_scenario(6)
    slot=source.slots[0]
    closures=[e.id for e in source.edges if slot.access_node in (e.source,e.target)]
    with pytest.raises(ValidationError,match='断连') as error:
        prepare_plan(source,{'closed_edges':closures})
    assert slot.id in str(error.value)
    assert len(source.edges)==32


def test_capacity_change_and_closure_conflict():
    source=generate_scenario(6)
    eid=source.edges[0].id
    with pytest.raises(ValidationError):
        prepare_plan(source,{'closed_edges':[eid],'capacities':[dict(edge_id=eid,capacity=2)]})


@pytest.mark.parametrize('algorithm',['baseline','greedy','sa','ga','nsga2'])
@pytest.mark.parametrize('limit',[0,1,2,4])
def test_constraints_hold_for_every_evaluated_candidate(algorithm,limit):
    problem=prepare_plan(generate_scenario(6),{'locked_machines':['M01'],'max_moves':limit})
    result=optimize_plan(problem,algorithm,seed=7,budget=65,population=8)
    assert result.evaluations==(1 if algorithm=='baseline' else 2 if algorithm=='greedy' else 65)
    for row in result.history:
        order=tuple(row['order'])
        problem.constraints.validate_order(order)
        assert sum(a!=b for a,b in zip(order,problem.constraints.reference))<=limit
    assert problem.constraints.moved(result.best.genome.order)<=limit
    if limit<2:
        assert result.best.genome.order==problem.constraints.reference


def test_all_locked_and_zero_demand_have_valid_result():
    source=replace(generate_scenario(6),flows=())
    problem=prepare_plan(source,{'locked_machines':[m.id for m in source.machines]})
    result=optimize_plan(problem,'nsga2',budget=25)
    assert result.stop_reason=='zero_demand'
    assert result.best.genome.order==source.initial_genome().order


def test_no_constraints_matches_existing_algorithm_history():
    from workshop_opt.algorithms import optimize
    source=generate_scenario(6)
    ordinary=optimize(source,'nsga2',seed=9,budget=60,population=8)
    planned=optimize_plan(prepare_plan(source,{}),'nsga2',seed=9,budget=60,population=8)
    assert ordinary.history==planned.history
    assert ordinary.best==planned.best


def test_reference_order_is_the_movement_origin():
    source=generate_scenario(6)
    reference=list(source.initial_assignment)
    reference[0],reference[1]=reference[1],reference[0]
    problem=prepare_plan(source,{'reference_order':reference,'reference_alpha':3,'max_moves':0})
    result=optimize_plan(problem,'ga',budget=20,population=5)
    assert result.best.genome.order==problem.scenario.initial_genome().order
    assert problem.scenario.initial_assignment==tuple(reference)


def test_projection_preserves_whole_cycles_and_dimension_feasibility():
    source=generate_scenario(6)
    problem=prepare_plan(source,{'max_moves':2})
    ref=problem.constraints.reference
    order=list(ref)
    order[:3]=[ref[1],ref[2],ref[0]]
    assert problem.constraints.project(tuple(order))==ref
    order=list(ref)
    order[0],order[1]=order[1],order[0]
    projected=problem.constraints.project(tuple(order))
    problem.constraints.validate_order(projected)
    assert projected==tuple(order)


def test_cycle_projection_rejects_size_incompatible_move():
    source=generate_scenario(6)
    reference=source.initial_genome().order
    machines=list(source.machines)
    machines[reference[0]]=replace(machines[reference[0]],width=4.)
    machines[reference[1]]=replace(machines[reference[1]],width=5.)
    slots=list(source.slots)
    slots[0]=replace(slots[0],width=4.)
    source=replace(source,machines=tuple(machines),slots=tuple(slots))
    problem=prepare_plan(source,{'max_moves':2})
    order=list(reference)
    order[0],order[1]=order[1],order[0]
    assert problem.constraints.project(tuple(order))==reference
    result=optimize_plan(problem,'nsga2',budget=100,population=8)
    for row in result.history:
        problem.constraints.validate_order(tuple(row['order']))


def test_zero_demand_allows_closed_network():
    source=replace(generate_scenario(6),flows=())
    problem=prepare_plan(source,{'closed_edges':[e.id for e in source.edges]})
    assert not problem.scenario.edges
    assert optimize_plan(problem,'nsga2',budget=10).stop_reason=='zero_demand'


def test_cli_malformed_changes_are_an_actionable_error(tmp_path,capsys):
    from workshop_opt.cli import main
    from workshop_opt.io import scenario_zip
    source=tmp_path/'source.zip'
    source.write_bytes(scenario_zip(generate_scenario(6)))
    changes=tmp_path/'broken.json'
    changes.write_text('{bad json',encoding='utf-8')
    assert main(['plan','--input',str(source),'--changes',str(changes),'--out',str(tmp_path/'result')])==2
    assert 'Error:' in capsys.readouterr().err
    assert not (tmp_path/'result').exists()
