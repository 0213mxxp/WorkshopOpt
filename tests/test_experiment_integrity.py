import hashlib
import json
import pytest
from workshop_opt.scenarios import generate_scenario
from workshop_opt.algorithms import optimize
from workshop_opt.artifacts import save_run,engine_hash
from workshop_opt.io import canonical_json
from workshop_opt.experiments import jobs_for,run_matrix,summarize
from workshop_opt.domain import ValidationError


def matrix(root,wrong=False):
    config=dict(kind="ablation",seeds=[0],generation_seed=42,budget=2)
    config_path=root/"config.json"
    config_path.write_text(json.dumps(config),encoding="utf-8")
    out=root/"experiment"
    out.mkdir()
    (out/"experiment.json").write_text(json.dumps(dict(config=config,engine_sha256=engine_hash())),encoding="utf-8")
    for job in jobs_for(config):
        key=hashlib.sha256(canonical_json(job).encode()).hexdigest()[:14]
        s=generate_scenario(job["n"],job["bottleneck"],43 if wrong else 42)
        params={k:v for k,v in job.items() if k not in {"n","bottleneck"}}
        if wrong:
            params["seed"]=99
        save_run(s,optimize(s,**params),out/"runs"/key)
    return out,config_path


def test_resume_must_bind_saved_run_to_job_and_generated_input(tmp_path):
    out,config=matrix(tmp_path,wrong=True)
    with pytest.raises(ValidationError):
        run_matrix(config,out,workers=1)


def test_summary_rejects_undeclared_run_even_if_valid(tmp_path):
    out,config=matrix(tmp_path)
    s=generate_scenario(12,True)
    save_run(s,optimize(s,"nsga2",seed=99,budget=2),out/"runs/unrelated")
    with pytest.raises(ValidationError):
        summarize(out)


@pytest.mark.parametrize("config",[{"kind":"ablation","seeds":[]},{"kind":"ablation","seeds":[0,0]},{"kind":"benchmark","seeds":[0],"sizes":[]},{"kind":"ablation","seeds":[True]}])
def test_invalid_or_empty_experiment_config_rejected(config):
    with pytest.raises(ValidationError):
        jobs_for(config)
