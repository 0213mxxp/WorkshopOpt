import hashlib
import json
import pytest
from workshop_opt.scenarios import generate_scenario
from workshop_opt.algorithms import optimize
from workshop_opt.artifacts import save_run,verify_run
from workshop_opt.domain import ValidationError


@pytest.fixture
def run(tmp_path):
    s=generate_scenario(6)
    save_run(s,optimize(s,"sa",budget=8),tmp_path)
    return tmp_path


def update_result(folder,updates):
    p=folder/"result.json"
    data=json.loads(p.read_text(encoding="utf-8"))
    data.update(updates)
    p.write_text(json.dumps(data),encoding="utf-8")
    refresh(folder)


def refresh(folder):
    p=folder/"metadata.json"
    meta=json.loads(p.read_text(encoding="utf-8"))
    for name in meta["file_sha256"]:
        meta["file_sha256"][name]=hashlib.sha256((folder/name).read_bytes()).hexdigest()
    p.write_text(json.dumps(meta),encoding="utf-8")


@pytest.mark.parametrize("updates",[{"best_score":-123456},{"scales":[0,0]},{"evaluations":0,"budget":0,"history":[]},{"baseline_score":99}])
def test_recomputed_scalar_and_budget_records_required(run,updates):
    update_result(run,updates)
    with pytest.raises(ValidationError):
        verify_run(run)


@pytest.mark.parametrize("filename,content",[("layout.csv",b"slot_id,machine_id\nS01,INVALID\n"),("routes.json",b"[]"),("metrics.csv",b"distance,pressure\n-1,-1\n"),("history.csv",b"evaluation,distance,pressure,best_score,alpha_index,order\n")])
def test_export_files_must_match_saved_solution(run,filename,content):
    (run/filename).write_bytes(content)
    refresh(run)
    with pytest.raises(ValidationError):
        verify_run(run)


def test_metadata_identity_must_match_result(run):
    p=run/"metadata.json"
    meta=json.loads(p.read_text(encoding="utf-8"))
    meta.update(algorithm="wrong",seed=-1,budget=-2,scenario_id="wrong")
    p.write_text(json.dumps(meta),encoding="utf-8")
    with pytest.raises(ValidationError):
        verify_run(run)


def test_manifest_wrong_type_is_validation_error(run):
    p=run/"metadata.json"
    meta=json.loads(p.read_text(encoding="utf-8"))
    meta["file_sha256"]=list(meta["file_sha256"])
    p.write_text(json.dumps(meta),encoding="utf-8")
    with pytest.raises(ValidationError):
        verify_run(run)
