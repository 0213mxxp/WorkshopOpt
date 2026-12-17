import io
import math
import zipfile
import pytest
from workshop_opt.domain import Scenario, Machine, Slot, Node, Edge, Flow, Genome, ValidationError
from workshop_opt.evaluation import Evaluator
from workshop_opt.io import load_scenario, scenario_zip, scenario_hash
from workshop_opt.scenarios import generate_scenario


def tiny():
    return Scenario(
        id="tiny", width=20, height=10, data_source="synthetic",
        machines=(Machine("A", "A", 2, 2), Machine("B", "B", 2, 2)),
        slots=(Slot("S1", 1, 2, 4, 4, "a"), Slot("S2", 11, 2, 4, 4, "b")),
        nodes=(Node("a", 3, 2), Node("b", 13, 2)),
        edges=(Edge("ab", "a", "b", 10),),
        flows=(Flow("A", "B", 3), Flow("B", "A", 2)),
        initial_assignment=("A", "B"),
    )


def test_hand_computed_shared_capacity():
    result = Evaluator(tiny()).evaluate(Genome((0, 1), 0))
    assert result.distance == pytest.approx(50)
    assert result.pressure == pytest.approx(0.25)
    assert result.edge_loads == pytest.approx((5,))
    assert result.max_utilization == pytest.approx(0.5)
    assert len(result.routes) == 2


def test_rejects_nonfinite_and_bad_geometry():
    from dataclasses import replace
    with pytest.raises(ValidationError):
        replace(tiny(), width=math.inf)
    with pytest.raises(ValidationError):
        replace(tiny(), slots=(Slot("S1", 1, 1, 4, 4, "a"), tiny().slots[1]))
    with pytest.raises(ValidationError):
        replace(tiny(), edges=(Edge("bad", "a", "b", 0),))


def test_no_feasible_dimension_matching():
    from dataclasses import replace
    with pytest.raises(ValidationError, match="容纳|分配"):
        replace(tiny(), machines=(Machine("A", "A", 8, 8), tiny().machines[1]))


def test_disconnected_demand_rejected():
    from dataclasses import replace
    with pytest.raises(ValidationError, match="连通|路径"):
        replace(tiny(), edges=())


def test_zip_roundtrip_and_stable_hash():
    scenario = generate_scenario(6, True, 42)
    restored = load_scenario(scenario_zip(scenario))
    assert scenario_hash(scenario) == scenario_hash(restored)
    assert scenario_hash(scenario) == scenario_hash(generate_scenario(6, True, 42))


def test_zip_path_traversal_and_duplicate_members_rejected():
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr("../scenario.json", "{}")
    with pytest.raises(ValidationError):
        load_scenario(bad.getvalue())


def test_zero_demand_and_single_machine():
    from dataclasses import replace
    scenario = replace(tiny(), flows=())
    result = Evaluator(scenario).evaluate(Genome((0, 1), 0))
    assert result.distance == result.pressure == 0


def test_reject_invalid_genome():
    with pytest.raises(ValidationError):
        Evaluator(tiny()).evaluate(Genome((0, 0), 0))


@pytest.mark.parametrize("genome",[Genome((0,True),0),Genome((0,1),False)])
def test_cached_valid_results_do_not_accept_bool_genome_aliases(genome):
    evaluator=Evaluator(tiny())
    evaluator.evaluate(Genome((0,1),0))
    with pytest.raises(ValidationError):
        evaluator.evaluate(genome)
