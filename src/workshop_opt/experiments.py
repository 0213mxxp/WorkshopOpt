"""Resumable evaluation-budget experiments with shared HV reference points."""
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
from functools import lru_cache
import json
from pathlib import Path
import pandas as pd
from .algorithms import optimize
from .algorithms.common import hypervolume_2d
from .artifacts import save_run, verify_run, engine_hash
from .domain import ValidationError
from .io import load_scenario, scenario_hash, canonical_json
from .scenarios import generate_scenario
from .algorithms.search import validate_search_parameters
from .run_archive import ensure_runs_available


def jobs_for(config):
    if not isinstance(config,dict) or not {"kind","seeds"}<=set(config) or set(config)-{"kind","seeds","budget","generation_seed","sizes"}:
        raise ValidationError("实验配置字段不完整或含未知字段")
    seeds=config["seeds"]
    if not isinstance(seeds,list) or not seeds or any(type(seed) is not int or not 0<=seed<=2**32-1 for seed in seeds) or len(set(seeds))!=len(seeds):
        raise ValidationError("实验种子必须是非空、无重复的非负整数列表")
    generation_seed=config.get("generation_seed",42)
    if type(generation_seed) is not int or not 0<=generation_seed<=2**32-1:
        raise ValidationError("仿真生成种子无效")
    for seed in seeds:
        validate_search_parameters("nsga2",seed=seed,budget=config.get("budget",1000))
    kind = config["kind"]
    sizes=config.get("sizes",[6,12,20])
    if kind=="benchmark" and (not isinstance(sizes,list) or not sizes or any(type(n) is not int or n not in (6,12,20) for n in sizes) or len(set(sizes))!=len(sizes)):
        raise ValidationError("基准规模必须是 6/12/20 中无重复的非空列表")
    if kind!="benchmark" and "sizes" in config:
        raise ValidationError("敏感性和消融实验使用固定的 12 设备场景")
    defaults = dict(budget=config.get("budget",1000),population=40,mutation_rate=0.15,weight=0.5,fixed_alpha=None)
    jobs = []
    if kind == "benchmark":
        for n in config.get("sizes",[6,12,20]):
            for bottleneck in (False,True):
                for algorithm in ("baseline","greedy"):
                    jobs.append(dict(n=n,bottleneck=bottleneck,algorithm=algorithm,seed=0,**defaults))
                for algorithm in ("sa","ga","nsga2"):
                    for seed in config["seeds"]:
                        jobs.append(dict(n=n,bottleneck=bottleneck,algorithm=algorithm,seed=seed,**defaults))
    elif kind == "sensitivity":
        for algorithm in ("ga","nsga2"):
            for population in (20,40,80):
                for rate in (0.05,0.15,0.30):
                    for seed in config["seeds"]:
                        params = dict(defaults,population=population,mutation_rate=rate)
                        jobs.append(dict(n=12,bottleneck=True,algorithm=algorithm,seed=seed,**params))
    elif kind == "ablation":
        for seed in config["seeds"]:
            for fixed_alpha in (None,0):
                params = dict(defaults,fixed_alpha=fixed_alpha)
                jobs.append(dict(n=12,bottleneck=True,algorithm="nsga2",seed=seed,**params))
    else:
        raise ValidationError("未知实验类型")
    return jobs


def job_id(job):
    return hashlib.sha256(canonical_json(job).encode()).hexdigest()[:14]


@lru_cache(maxsize=64)
def _expected_input_hash(n,bottleneck,generation_seed):
    return scenario_hash(generate_scenario(n,bottleneck,generation_seed))


def verify_job_run(folder,job,*,generation_seed,expected_engine_sha256):
    info=verify_run(folder)
    result=json.loads((Path(folder)/"result.json").read_text(encoding="utf-8"))
    meta=json.loads((Path(folder)/"metadata.json").read_text(encoding="utf-8"))
    for key in ("algorithm","seed","budget"):
        if result[key]!=job[key]:
            raise ValidationError(f"保存运行与声明任务的 {key} 不一致")
    expected={key:job[key] for key in ("population","mutation_rate","weight","fixed_alpha")}
    if result["config"]!=expected or meta["engine_sha256"]!=expected_engine_sha256:
        raise ValidationError("保存运行的搜索配置或引擎与声明任务不一致")
    if info["input_sha256"]!=_expected_input_hash(job["n"],job["bottleneck"],generation_seed):
        raise ValidationError("保存运行的输入与声明的仿真生成配置不一致")
    return info


def verified_matrix_folders(output):
    output=Path(output)
    try:
        signature=json.loads((output/"experiment.json").read_text(encoding="utf-8"))
        config=signature["config"]
        jobs=jobs_for(config)
        folders=ensure_runs_available(output)
        actual={folder.name:folder for folder in folders}
        expected={job_id(job):job for job in jobs}
        if set(actual)!=set(expected):
            raise ValidationError("实验运行目录与配置声明的任务集合不一致（缺失或混入无关运行）")
        for key,job in expected.items():
            verify_job_run(actual[key],job,generation_seed=config.get("generation_seed",42),expected_engine_sha256=signature["engine_sha256"])
        return [actual[key] for key in sorted(expected)]
    except (OSError,ValueError,KeyError,TypeError) as exc:
        if isinstance(exc,ValidationError):
            raise
        raise ValidationError(f"实验记录校验失败：{exc}") from exc


def _job(job,folder,generation_seed):
    scenario = generate_scenario(job["n"],job["bottleneck"],generation_seed)
    params = {k:v for k,v in job.items() if k not in {"n","bottleneck"}}
    result = optimize(scenario,**params)
    save_run(scenario,result,folder)
    return str(folder)


def run_matrix(config_path,output,workers=4):
    try:
        config=json.loads(Path(config_path).read_text(encoding="utf-8"))
    except (ValueError,OSError) as exc:
        raise ValidationError(f"实验配置读取失败：{exc}") from exc
    jobs=jobs_for(config)
    if type(workers) is not int or not 1<=workers<=16:
        raise ValidationError("workers 必须为 1～16")
    output=Path(output)
    output.mkdir(parents=True,exist_ok=True)
    signature=dict(config=config,engine_sha256=engine_hash())
    manifest=output/"experiment.json"
    if manifest.exists() and json.loads(manifest.read_text(encoding="utf-8"))!=signature:
        raise ValidationError("实验配置或计算引擎已变化；请使用新的输出目录")
    if (output/"runs.zip").exists():
        ensure_runs_available(output)
    expected={job_id(job):job for job in jobs}
    runs=output/"runs"
    existing={folder.name:folder for folder in runs.iterdir()} if runs.exists() else {}
    if set(existing)-set(expected):
        raise ValidationError("实验目录混入了未声明的运行记录")
    pending=[]
    generation_seed=config.get("generation_seed",42)
    for key,job in expected.items():
        folder=runs/key
        if (folder/"metadata.json").exists():
            verify_job_run(folder,job,generation_seed=generation_seed,expected_engine_sha256=signature["engine_sha256"])
        elif folder.exists() and any(folder.iterdir()):
            raise ValidationError(f"检测到不完整结果，请检查后移走该目录再继续：{folder}")
        else:
            pending.append((job,folder))
    manifest.write_text(json.dumps(signature,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"{config['kind']}: {len(jobs)} runs, {len(jobs)-len(pending)} verified/resumed",flush=True)
    if pending:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures=[pool.submit(_job,job,folder,generation_seed) for job,folder in pending]
            for count,future in enumerate(as_completed(futures),1):
                future.result()
                if count%10==0 or count==len(futures):
                    print(f"completed {count}/{len(futures)}",flush=True)
    return summarize(output)


def summarize(output):
    output = Path(output)
    records,results = [],[]
    if (output/"experiment.json").exists():
        folders=verified_matrix_folders(output)
    else:
        folders=ensure_runs_available(output)
        for folder in folders:
            verify_run(folder)
    for folder in folders:
        result = json.loads((folder/"result.json").read_text(encoding="utf-8"))
        meta = json.loads((folder/"metadata.json").read_text(encoding="utf-8"))
        best,base = result["best"],result["baseline"]
        config = result["config"]
        row = dict(run_id=folder.name,scenario=meta["scenario_id"],algorithm=result["algorithm"],seed=result["seed"],population=config["population"],mutation_rate=config["mutation_rate"],fixed_alpha="joint" if config["fixed_alpha"] is None else str(config["fixed_alpha"]),budget=result["budget"],evaluations=result["evaluations"],elapsed_s=result["elapsed_s"],distance=best["distance"],pressure=best["pressure"],max_utilization=best["max_utilization"],overloaded_edges=best["overloaded_edges"],score=result["best_score"],distance_gain_pct=100*(1-best["distance"]/base["distance"]) if base["distance"] else None,pressure_gain_pct=100*(1-best["pressure"]/base["pressure"]) if base["pressure"] else None,pareto_points=len(result["pareto"]))
        records.append(row)
        results.append(result)
    references = {}
    for sid in sorted({r["scenario"] for r in records}):
        selected = [(row,res) for row,res in zip(records,results) if row["scenario"] == sid]
        points = [(ev["distance"]/res["scales"][0],ev["pressure"]/res["scales"][1]) for _,res in selected for ev in [res["baseline"],*res["pareto"]]]
        reference = []
        for axis in (0,1):
            low,high = min(p[axis] for p in points),max(p[axis] for p in points)
            reference.append(high*1.1 if high>low else high+1)
        references[sid] = reference
        for row,res in selected:
            normalized = [(ev["distance"]/res["scales"][0],ev["pressure"]/res["scales"][1]) for ev in res["pareto"]]
            row["hypervolume"] = hypervolume_2d(normalized,reference)
    frame = pd.DataFrame(records)
    frame.to_csv(output/"raw.csv",index=False,encoding="utf-8-sig")
    groups = ["scenario","algorithm","population","mutation_rate","fixed_alpha"]
    summary = frame.groupby(groups,dropna=False)[["score","distance_gain_pct","pressure_gain_pct","hypervolume","elapsed_s"]].agg(["mean","std","count"])
    summary.to_csv(output/"summary.csv",encoding="utf-8-sig")
    (output/"hypervolume_reference.json").write_text(json.dumps(references,indent=2),encoding="utf-8")
    print(f"saved {len(frame)} actual runs to {output}",flush=True)
    return frame
