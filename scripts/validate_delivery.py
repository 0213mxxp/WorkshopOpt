"""Verify declared full matrices, archive-only delivery and derived reports."""
import argparse
from datetime import datetime
import json
from math import isclose,isfinite
from pathlib import Path
import zipfile
from zoneinfo import ZoneInfo
import pandas as pd
from workshop_opt.artifacts import verify_run,engine_hash,software_versions
from workshop_opt.analysis_artifacts import verify_analysis
from workshop_opt.planning_artifacts import verify_plan,PLAN_FILES
from workshop_opt.planning_experiments import verify_tradeoff
from workshop_opt.robustness import verify_robustness
from workshop_opt.algorithms.common import dominates,hypervolume_2d
from workshop_opt.domain import Genome,ValidationError
from workshop_opt.evaluation import Evaluator
from workshop_opt.experiments import verified_matrix_folders
from workshop_opt.io import load_scenario
from workshop_opt.result_validation import require
from workshop_opt.run_archive import RUN_FILES,MAX_MEMBER_BYTES
from workshop_opt.zip_utils import read_member

ROOT=Path(__file__).resolve().parents[1]


def check_tables(directory,folders):
    raw=pd.read_csv(directory/"raw.csv",keep_default_na=False)
    require(len(raw)==len(folders) and raw.run_id.is_unique and set(raw.run_id)=={p.name for p in folders},"原始汇总表的运行集合与实际记录不一致")
    rows={row["run_id"]:row for row in raw.to_dict("records")}
    results=[]
    for folder in folders:
        result=json.loads((folder/"result.json").read_text(encoding="utf-8"))
        meta=json.loads((folder/"metadata.json").read_text(encoding="utf-8"))
        row=rows[folder.name]
        best,base,config=result["best"],result["baseline"],result["config"]
        labels=dict(scenario=meta["scenario_id"],algorithm=result["algorithm"],fixed_alpha="joint" if config["fixed_alpha"] is None else str(config["fixed_alpha"]))
        for key,value in labels.items():
            require(str(row[key])==str(value),f"汇总表身份字段不一致：{key}")
        expected=dict(seed=result["seed"],population=config["population"],mutation_rate=config["mutation_rate"],budget=result["budget"],evaluations=result["evaluations"],elapsed_s=result["elapsed_s"],distance=best["distance"],pressure=best["pressure"],max_utilization=best["max_utilization"],overloaded_edges=best["overloaded_edges"],score=result["best_score"],pareto_points=len(result["pareto"]))
        for key,value in expected.items():
            require(isclose(float(row[key]),float(value),rel_tol=1e-12,abs_tol=1e-12),f"汇总表数值不一致：{key}")
        for key,target in (("distance_gain_pct","distance"),("pressure_gain_pct","pressure")):
            expected_value=100*(1-best[target]/base[target]) if base[target] else None
            require(row[key]=="" if expected_value is None else isclose(float(row[key]),expected_value,rel_tol=1e-12,abs_tol=1e-12),f"改善率不一致：{key}")
        results.append((row,result))
    references=json.loads((directory/"hypervolume_reference.json").read_text(encoding="utf-8"))
    require(set(references)==set(raw.scenario),"Hypervolume 参考点场景集合不一致")
    for scene in sorted(set(raw.scenario)):
        selected=[(row,res) for row,res in results if row["scenario"]==scene]
        points=[(ev["distance"]/res["scales"][0],ev["pressure"]/res["scales"][1]) for _,res in selected for ev in [res["baseline"],*res["pareto"]]]
        expected_ref=[]
        for axis in (0,1):
            low,high=min(p[axis] for p in points),max(p[axis] for p in points)
            expected_ref.append(high*1.1 if high>low else high+1)
        require(len(references[scene])==2 and all(isfinite(v) and isclose(v,e,rel_tol=1e-12,abs_tol=1e-12) for v,e in zip(references[scene],expected_ref)),"Hypervolume 参考点与结果不一致")
        for row,res in selected:
            points=[(ev["distance"]/res["scales"][0],ev["pressure"]/res["scales"][1]) for ev in res["pareto"]]
            require(isclose(float(row["hypervolume"]),hypervolume_2d(points,expected_ref),rel_tol=1e-12,abs_tol=1e-12),"Hypervolume 汇总数值不一致")
    groups=["scenario","algorithm","population","mutation_rate","fixed_alpha"]
    numeric=raw.copy()
    for column in ("score","distance_gain_pct","pressure_gain_pct","hypervolume","elapsed_s"):
        numeric[column]=pd.to_numeric(numeric[column],errors="coerce")
    expected=numeric.groupby(groups,dropna=False)[["score","distance_gain_pct","pressure_gain_pct","hypervolume","elapsed_s"]].agg(["mean","std","count"])
    actual=pd.read_csv(directory/"summary.csv",header=[0,1],index_col=list(range(5)))
    try:
        pd.testing.assert_frame_equal(actual,expected,check_dtype=False,rtol=1e-12,atol=1e-12,check_index_type=False)
    except AssertionError as exc:
        raise ValidationError("均值/标准差/样本数汇总表与原始记录不一致") from exc


def collect_run_folders(root):
    folders=[]
    for kind in ("benchmark","sensitivity","ablation"):
        directory=root/"outputs"/kind
        signature=json.loads((directory/"experiment.json").read_text(encoding="utf-8"))
        declared=json.loads((root/"configs"/(kind+".json")).read_text(encoding="utf-8"))
        require(signature["config"]==declared and declared["kind"]==kind,"实验清单与交付配置不一致")
        require(signature["engine_sha256"]==engine_hash(),"交付实验使用了不同的计算引擎")
        members=verified_matrix_folders(directory)
        check_tables(directory,members)
        folders.extend(members)
    return folders+[root/"outputs/demo"]


def validate(root):
    root=Path(root).resolve()
    folders=collect_run_folders(root)
    count,samples=0,0
    for folder in folders:
        info=verify_run(folder)
        require(info["valid"] and info["engine_matches"],"交付结果无效或引擎不匹配")
        count+=info["verified_solutions"]
        result=json.loads((folder/"result.json").read_text(encoding="utf-8"))
        evaluator=Evaluator(load_scenario(folder/"scenario.zip"))
        history=result["history"]
        for k in sorted({0,len(history)//2,len(history)-1}):
            row=history[k]
            actual=evaluator.evaluate(Genome(tuple(row["order"]),row["alpha_index"]))
            require(actual.objectives==(row["distance"],row["pressure"]),"评价历史抽查不一致")
            samples+=1
    exact_count=0
    for scenario_id in ("synthetic-6-normal","synthetic-6-bottleneck"):
        values=json.loads((root/"outputs/exact"/(scenario_id+".json")).read_text(encoding="utf-8"))
        require(isinstance(values,list) and bool(values),"精确参考不能为空")
        evaluator=Evaluator(load_scenario(root/"data/scenarios"/(scenario_id+".zip")))
        for value in values:
            actual=evaluator.evaluate(Genome(tuple(value["genome"]["order"]),value["genome"]["alpha_index"]))
            require(actual.objectives==(value["distance"],value["pressure"]),"精确参考指标不一致")
            require(not any(dominates((v["distance"],v["pressure"]),actual.objectives) for v in values),"精确参考包含被支配点")
            exact_count+=1
        for folder in root.joinpath("outputs/benchmark/runs").iterdir():
            meta=json.loads((folder/"metadata.json").read_text(encoding="utf-8"))
            if meta["scenario_id"]==scenario_id:
                result=json.loads((folder/"result.json").read_text(encoding="utf-8"))
                require(all(any(v["distance"]<=p["distance"] and v["pressure"]<=p["pressure"] for v in values) for p in result["pareto"]),"启发式点与精确参考矛盾")
    download=root/"outputs/ui/downloaded-run.zip"
    if download.exists():
        target=root/".superpowers/audit2/download-verified"
        target.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(download) as z:
            require(len(z.namelist())==len(RUN_FILES) and set(z.namelist())==RUN_FILES,"下载运行包条目不完整或重复")
            for name in RUN_FILES:
                (target/name).write_bytes(read_member(z,name,MAX_MEMBER_BYTES))
        download_info=verify_run(target)
        require(download_info["valid"] and download_info["engine_matches"],"浏览器下载包验证失败或来自旧引擎")
    diagnostic_download=root/"outputs/ui/downloaded-analysis.zip"
    if diagnostic_download.exists():
        target=root/".superpowers/explainability/analysis-download-verified"
        target.mkdir(parents=True,exist_ok=True)
        allowed={"scenario.zip","analysis.json","channels.csv","contributions.csv","pressure-sweep.csv"}
        with zipfile.ZipFile(diagnostic_download) as z:
            require(len(z.namelist())==len(allowed) and set(z.namelist())==allowed,"下载分析包条目不完整或重复")
            for name in allowed:
                (target/name).write_bytes(read_member(z,name,MAX_MEMBER_BYTES))
        diagnostic_info=verify_analysis(target)
        require(diagnostic_info["valid"] and diagnostic_info["engine_matches"] and diagnostic_info["analysis_source_matches"],"浏览器分析包与当前输入或分析代码不一致")
    analysis_info=verify_analysis(root/"outputs/analysis")
    require(analysis_info["valid"] and analysis_info["engine_matches"] and analysis_info["analysis_source_matches"],"示例压力分析与当前输入或代码不一致")
    planning_info=verify_plan(root/'outputs/replanning-demo')
    require(planning_info['valid'] and planning_info['engine_matches'] and planning_info['planning_source_matches'],'重规划示例与当前源码不一致')
    for filename in ('downloaded-plan.zip','downloaded-plan-zero.zip','downloaded-plan-network.zip'):
        downloaded=root/'outputs/ui'/filename
        if downloaded.exists():
            target=root/'.superpowers/replanning'/filename.removesuffix('.zip')
            target.mkdir(parents=True,exist_ok=True)
            with zipfile.ZipFile(downloaded) as z:
                require(set(z.namelist())==PLAN_FILES|{'planning.json'} and len(z.namelist())==len(PLAN_FILES)+1,'浏览器规划包清单不一致')
                for name in z.namelist():
                    (target/name).write_bytes(read_member(z,name,MAX_MEMBER_BYTES))
            downloaded_info=verify_plan(target)
            require(downloaded_info['valid'] and downloaded_info['engine_matches'] and downloaded_info['planning_source_matches'],'浏览器规划包语义校验失败')
    relocation_info=verify_tradeoff(root/'outputs/relocation')
    robustness_info=verify_robustness(root/'outputs/robustness')
    for directory in sorted((root/'outputs/robustness/instances').iterdir()):
        if directory.is_dir():
            check_tables(directory,verified_matrix_folders(directory))
    from build_showcase import render
    from joint_study import verify_joint
    from reroute_study import verify_study
    require((root / 'WorkshopOpt.html').read_text(encoding='utf-8') == render(root).decode('utf-8'),
            '离线演示页与实验记录不一致')
    from workshop_opt.reroute_artifacts import verify_reroute
    from workshop_opt.scenarios import generate_scenario
    from workshop_opt.io import scenario_hash
    paired = verify_study(root/'outputs/reroute', root=root)
    joint_cases = verify_joint(root/'outputs/joint', root=root)
    for label, status in [('bottleneck', 'proven_infeasible'), ('normal', 'capacity_met')]:
        archive = root/'outputs/ui'/f'downloaded-reroute-{label}.zip'
        info = verify_reroute(archive)
        example = generate_scenario(12 if label == 'bottleneck' else 20, label == 'bottleneck', 42)
        with zipfile.ZipFile(archive) as z:
            meta = json.loads(z.read('reroute.json'))
        require(meta['input_sha256'] == scenario_hash(example) and meta['budget'] == 100 and
                meta['genome'] == dict(order=list(example.initial_genome().order), alpha_index=0),
                '浏览器重路由包未使用约定的场景与初始布局')
        require(info['engine_matches'] and info['reroute_source_matches'] and info['feasibility']==status,
                '浏览器重路由包与当前引擎或预期容量结论不一致')
    summary=dict(reroute_verified=True,reroute_pairs=paired['pairs'],planning_verified=True,relocation_plans=relocation_info['plans'],robustness_nominal_runs=robustness_info['nominal_runs'],perturbation_evaluations=robustness_info['perturbation_evaluations'],analysis_verified=True,validated_at=datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),run_folders=len(folders),verified_solution_entries=count,recomputed_history_samples=samples,exact_reference_points=exact_count,engine_sha256=engine_hash(),software=software_versions(),matrix_membership_checked=True,report_tables_checked=True,passed=True)
    summary['joint_cases'] = joint_cases
    (root/"outputs/validation.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=ROOT)
    args=parser.parse_args()
    try:
        print(json.dumps(validate(args.root),ensure_ascii=False,indent=2))
    except (ValidationError,OSError,ValueError,KeyError,TypeError) as exc:
        parser.exit(2,f"Validation failed: {exc}\n")


if __name__=="__main__":
    main()
