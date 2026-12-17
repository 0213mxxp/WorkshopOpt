import io,json,zipfile
from pathlib import Path
import pytest
from workshop_opt.analysis import SolutionAnalysis
from workshop_opt.analysis_artifacts import analysis_files,analysis_zip,save_analysis
from workshop_opt.algorithms import optimize
from workshop_opt.artifacts import save_run
from workshop_opt.cli import main
from workshop_opt.domain import ValidationError
from workshop_opt.evaluation import Evaluator
from workshop_opt.io import load_scenario,scenario_hash
from workshop_opt.scenarios import generate_scenario


def test_bundle_contains_replayable_input_and_selected_solution():
    s=generate_scenario(6,True)
    ev=Evaluator(s).evaluate(s.initial_genome())
    analysis=SolutionAnalysis(s,ev)
    with zipfile.ZipFile(io.BytesIO(analysis_zip(analysis,demand_factor=1.5,capacity_factor=2))) as z:
        assert set(z.namelist())=={"scenario.zip","analysis.json","channels.csv","contributions.csv","pressure-sweep.csv"}
        report=json.loads(z.read("analysis.json"))
        assert report["mode"]=="fixed_routes_not_reoptimized"
        assert report["input_sha256"]==scenario_hash(load_scenario(z.read("scenario.zip")))
        assert report["selected_evaluation"]["genome"]["order"]==list(ev.genome.order)
        assert report["projection"]["distance"]==pytest.approx(ev.distance*1.5)
        assert report["projection"]["pressure"]==pytest.approx(ev.pressure*(1.5/2)**2)


def test_save_diagnostics_refuses_nonempty_output(tmp_path):
    s=generate_scenario(6)
    a=SolutionAnalysis(s,Evaluator(s).evaluate(s.initial_genome()))
    save_analysis(a,tmp_path)
    with pytest.raises(ValidationError):
        save_analysis(a,tmp_path)


def test_cli_can_analyze_a_verified_pareto_solution(tmp_path):
    s=generate_scenario(6,True)
    result=optimize(s,"nsga2",budget=40,population=8)
    save_run(s,result,tmp_path/"run")
    assert main(["analyze",str(tmp_path/"run"),"--solution","pareto:1","--demand-factor","1.5","--capacity-factor","2","--out",str(tmp_path/"analysis")])==0
    report=json.loads((tmp_path/"analysis/analysis.json").read_text(encoding="utf-8"))
    assert report["selected_evaluation"]["genome"]["order"]==list(result.pareto[0].genome.order)
    assert main(["analyze",str(tmp_path/"run"),"--solution","pareto:999","--out",str(tmp_path/"bad")])==2



def test_analysis_output_file_is_not_overwritten(tmp_path):
    s=generate_scenario(6)
    analysis=SolutionAnalysis(s,Evaluator(s).evaluate(s.initial_genome()))
    existing=tmp_path/"existing.zip"
    existing.write_bytes(b"keep")
    with pytest.raises(ValidationError):
        save_analysis(analysis,existing)
    assert existing.read_bytes()==b"keep"



def test_analysis_verifier_recomputes_forecast_and_csvs(tmp_path):
    from workshop_opt.analysis_artifacts import verify_analysis
    s=generate_scenario(6,True)
    a=SolutionAnalysis(s,Evaluator(s).evaluate(s.initial_genome()))
    save_analysis(a,tmp_path,demand_factor=1.5,capacity_factor=2)
    assert verify_analysis(tmp_path)["valid"]
    p=tmp_path/"analysis.json"
    report=json.loads(p.read_text(encoding="utf-8"))
    report["projection"]["pressure"]=0
    p.write_text(json.dumps(report),encoding="utf-8")
    with pytest.raises(ValidationError):
        verify_analysis(tmp_path)


def test_analysis_verifier_rejects_inconsistent_channels(tmp_path):
    from workshop_opt.analysis_artifacts import verify_analysis
    s=generate_scenario(6,True)
    a=SolutionAnalysis(s,Evaluator(s).evaluate(s.initial_genome()))
    save_analysis(a,tmp_path)
    (tmp_path/"channels.csv").write_text("edge_id,load\nFAKE,0\n",encoding="utf-8")
    with pytest.raises(ValidationError):
        verify_analysis(tmp_path)



def test_valid_selected_projection_survives_unrepresentable_sweep_cells(tmp_path):
    from dataclasses import replace
    from test_analysis import simple
    from workshop_opt.domain import Edge,Flow
    from workshop_opt.analysis_artifacts import verify_analysis
    s=replace(simple(),edges=(Edge("ab","a","b",1e-6),),flows=(Flow("A","B",1e9),))
    a=SolutionAnalysis(s,Evaluator(s).evaluate(s.initial_genome()))
    save_analysis(a,tmp_path,demand_factor=1e-170,capacity_factor=1e-200)
    report=json.loads((tmp_path/"analysis.json").read_text(encoding="utf-8"))
    assert report["projection"]["pressure"]>0
    assert report["unrepresentable_sweep_points"]
    assert "unrepresentable" in (tmp_path/"pressure-sweep.csv").read_text(encoding="utf-8-sig")
    assert verify_analysis(tmp_path)["valid"]
