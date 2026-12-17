import json
import pytest
from workshop_opt.scenarios import generate_scenario
from workshop_opt.algorithms import optimize
from workshop_opt.artifacts import save_run, verify_run, solution_zip
from workshop_opt.domain import ValidationError


def test_export_recomputes_and_checks_integrity(tmp_path):
    s = generate_scenario(6,True)
    r = optimize(s,"nsga2",seed=3,budget=30,population=8)
    folder = tmp_path/"中文结果"
    save_run(s,r,folder)
    assert verify_run(folder)["verified_solutions"] >= 2
    payload = json.loads((folder/"result.json").read_text(encoding="utf-8"))
    payload["best"]["distance"] += 1
    (folder/"result.json").write_text(json.dumps(payload),encoding="utf-8")
    with pytest.raises(ValidationError,match="校验|不一致"):
        verify_run(folder)


def test_solution_bundle_contains_reproduction_inputs():
    import zipfile,io
    s = generate_scenario(6)
    r = optimize(s,"sa",budget=5)
    with zipfile.ZipFile(io.BytesIO(solution_zip(s,r))) as z:
        assert {"scenario.zip","result.json","layout.csv","routes.json","metadata.json"} <= set(z.namelist())
