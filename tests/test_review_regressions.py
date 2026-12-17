"""Independent review findings: reproduce each defect before fixing it."""
from dataclasses import replace
import io
import json
import zipfile
from unittest.mock import patch
import numpy as np
import pytest
from workshop_opt.domain import ValidationError, Edge, Genome
from workshop_opt.scenarios import generate_scenario
from workshop_opt.io import from_dict, scenario_hash, scenario_zip, load_scenario
from workshop_opt.evaluation import Evaluator
from workshop_opt.algorithms import optimize
from workshop_opt.algorithms.common import dominates
from workshop_opt.artifacts import software_versions, save_run, verify_run
from workshop_opt.experiments import summarize


@pytest.mark.parametrize("self_flow",[False,True])
def test_each_demand_row_validated_before_aggregation(self_flow):
    data = generate_scenario(6).as_dict()
    a,b = ("M01","M01") if self_flow else ("M01","M02")
    data["flows"] = [dict(source=a,target=b,demand=-5),dict(source=a,target=b,demand=5 if self_flow else 10)]
    with pytest.raises(ValidationError):
        from_dict(data)


def test_extreme_capacity_raises_validation_instead_of_nonfinite_result():
    s = generate_scenario(6,True)
    with pytest.raises(ValidationError):
        extreme = replace(s,edges=tuple(replace(e,capacity=1e-200) for e in s.edges))
        Evaluator(extreme).evaluate(extreme.initial_genome())


def test_oversized_csv_field_is_a_validation_error():
    original = scenario_zip(generate_scenario(6))
    stream = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(original)) as source,zipfile.ZipFile(stream,"w",zipfile.ZIP_DEFLATED) as dest:
        for name in source.namelist():
            data = source.read(name)
            if name == "machines.csv":
                text = data.decode("utf-8-sig")
                text = text.replace("设备 01","A"*140000)
                data = text.encode("utf-8-sig")
            dest.writestr(name,data)
    with pytest.raises(ValidationError):
        load_scenario(stream.getvalue())


@pytest.mark.parametrize("seed",[float("nan"),True,1.5,-1])
def test_generator_seed_is_optional_bounded_integer(seed):
    data = generate_scenario(6).as_dict()
    data["generator_seed"] = seed
    with pytest.raises(ValidationError):
        from_dict(data)


def test_numeric_representations_roundtrip_and_export_verify(tmp_path):
    data = generate_scenario(6).as_dict()
    for machine in data["machines"]:
        machine["width"],machine["height"] = int(machine["width"]),int(machine["height"])
    scenario = from_dict(data)
    assert scenario_hash(scenario) == scenario_hash(load_scenario(scenario_zip(scenario)))
    result = optimize(scenario,"sa",budget=3)
    save_run(scenario,result,tmp_path/"ints")
    assert verify_run(tmp_path/"ints")["valid"]


def test_numpy_metadata_has_runtime_fallback():
    import importlib.metadata
    actual = importlib.metadata.version
    with patch("importlib.metadata.version",side_effect=lambda name:None if name=="numpy" else actual(name)):
        assert software_versions()["numpy"] == np.__version__


def test_endpoint_weight_representative_is_nondominated():
    result = optimize(generate_scenario(6,True,42),"nsga2",seed=5,budget=200,population=12,weight=1.0)
    assert not any(dominates(e.objectives,result.best.objectives) for e in result.pareto)


def test_hypervolume_reference_includes_initial_baseline(tmp_path):
    scenario = generate_scenario(12,True)
    result = optimize(scenario,"nsga2",seed=42,budget=500)
    save_run(scenario,result,tmp_path/"runs"/"one")
    summarize(tmp_path)
    references = json.loads((tmp_path/"hypervolume_reference.json").read_text())
    assert references[scenario.id][0] >= 1.1
    assert references[scenario.id][1] >= 1.1


def test_failed_rerun_does_not_export_previous_result():
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"),default_timeout=30).run()
    next(button for button in app.button if button.label=="运行优化").click().run()
    assert "result" in app.session_state
    app.selectbox(key="algorithm").select("遗传算法 · GA")
    with patch("workshop_opt.dashboard.optimize",side_effect=ValidationError("test rejected input")):
        next(button for button in app.button if button.label=="运行优化").click().run()
    assert not app.exception
    assert "result" not in app.session_state
