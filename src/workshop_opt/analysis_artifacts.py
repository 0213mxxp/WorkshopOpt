"""Replayable fixed-route analysis bundles; no optimized-result fields are changed."""
from dataclasses import asdict,fields
from datetime import datetime
from zoneinfo import ZoneInfo
import csv,hashlib,io,json,zipfile
from pathlib import Path
from .analysis import Channel,Contribution,SolutionAnalysis
from .artifacts import engine_hash,software_versions,_load_json,MAX_EXPORT_BYTES
from .domain import ValidationError,Genome
from .evaluation import Evaluator
from .io import scenario_hash,scenario_zip,load_scenario,canonical_json

ASSUMPTIONS=["The selected machine assignment and every OD path remain fixed.","All positive demands are multiplied uniformly; all physical edge capacities are multiplied uniformly.","Pressure is a steady-flow capacity proxy, not queue waiting time or production throughput.","Thresholds apply only to these routes and this demand composition; they are not global investment optima."]


def csv_bytes(rows,names):
    text=io.StringIO(newline="")
    writer=csv.DictWriter(text,fieldnames=names)
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue().encode("utf-8-sig")


def sweep_axes(demand_factor,capacity_factor):
    return tuple(sorted({0.5,0.75,1.0,1.25,1.5,2.0,float(demand_factor)})),tuple(sorted({0.5,1.0,1.5,2.0,float(capacity_factor)}))


SCALAR_FIELDS=["demand_factor","capacity_factor","target_utilization","distance","pressure","max_utilization","overloaded_edges","above_target_edges","excess_tasks","required_capacity_factor","capacity_requirement_status","maximum_demand_factor","demand_ceiling_status"]


def pressure_grid(analysis,demands,capacities,target_utilization=1.0):
    rows=[]
    for capacity in capacities:
        for demand in demands:
            try:
                projected=analysis.project(demand_factor=demand,capacity_factor=capacity,target_utilization=target_utilization)
                row={key:getattr(projected,key) for key in SCALAR_FIELDS}
                row.update(status="finite",error="")
            except ValidationError as exc:
                row={key:None for key in SCALAR_FIELDS}
                row.update(demand_factor=demand,capacity_factor=capacity,target_utilization=target_utilization,status="unrepresentable",error=str(exc))
            rows.append(row)
    return tuple(rows)


def analysis_files(analysis,*,demand_factor=1.0,capacity_factor=1.0,target_utilization=1.0,source_run=None):
    if not isinstance(analysis,SolutionAnalysis):
        raise ValidationError("导出需要已验证的方案诊断")
    projection=analysis.project(demand_factor=demand_factor,capacity_factor=capacity_factor,target_utilization=target_utilization)
    demands,capacities=sweep_axes(projection.demand_factor,projection.capacity_factor)
    sweep=pressure_grid(analysis,demands,capacities,projection.target_utilization)
    report=dict(analysis_schema_version="1.0",created_at=datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),mode="fixed_routes_not_reoptimized",assumptions=ASSUMPTIONS,scenario_id=analysis.scenario.id,data_source=analysis.scenario.data_source,input_sha256=scenario_hash(analysis.scenario),engine_sha256=engine_hash(),analysis_source_sha256=hashlib.sha256(Path(__file__).with_name("analysis.py").read_bytes().replace(b"\r\n",b"\n")).hexdigest(),software=software_versions(),selected_evaluation=analysis.evaluation.as_dict(),channels=[asdict(c) for c in analysis.channels],projection=projection.as_dict(),sweep_axes=dict(demand_factors=demands,capacity_factors=capacities),source_run=source_run)
    report["unrepresentable_sweep_points"]=[dict(demand_factor=row["demand_factor"],capacity_factor=row["capacity_factor"],reason=row["error"]) for row in sweep if row["status"]!="finite"]

    return {"scenario.zip":scenario_zip(analysis.scenario),"analysis.json":json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False).encode("utf-8"),"channels.csv":csv_bytes((asdict(c) for c in analysis.channels),[f.name for f in fields(Channel)]),"contributions.csv":csv_bytes((asdict(c) for channel in analysis.channels for c in analysis.contributors(channel.edge_id)),[f.name for f in fields(Contribution)]),"pressure-sweep.csv":csv_bytes(sweep,SCALAR_FIELDS+["status","error"])}


def analysis_zip(analysis,**options):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w",zipfile.ZIP_DEFLATED) as z:
        for name,content in analysis_files(analysis,**options).items():
            z.writestr(name,content)
    return stream.getvalue()


def save_analysis(analysis,folder,**options):
    folder=Path(folder)
    if folder.exists() and not folder.is_dir():
        raise ValidationError("分析输出必须为目录，不能覆盖已有文件")
    if folder.exists() and any(folder.iterdir()):
        raise ValidationError("分析目录非空，拒绝覆盖")
    payloads=analysis_files(analysis,**options)
    folder.mkdir(parents=True,exist_ok=True)
    for name,content in payloads.items():
        temporary=folder/(name+".tmp")
        temporary.write_bytes(content)
        temporary.replace(folder/name)
    return folder



def verify_analysis(folder):
    folder=Path(folder)
    try:
        scenario=load_scenario(folder/"scenario.zip")
        report=_load_json(folder/"analysis.json")
        if not isinstance(report,dict) or report.get("analysis_schema_version")!="1.0" or report.get("mode")!="fixed_routes_not_reoptimized":
            raise ValidationError("不支持的压力分析格式或模式")
        saved=report["selected_evaluation"]
        evaluation=Evaluator(scenario,cache_size=0).evaluate(Genome(tuple(saved["genome"]["order"]),saved["genome"]["alpha_index"]))
        if canonical_json(saved)!=canonical_json(evaluation.as_dict()):
            raise ValidationError("分析的参考方案与输入不一致")
        projection=report["projection"]
        if not isinstance(projection,dict) or report["source_run"] is not None and not isinstance(report["source_run"],dict):
            raise ValidationError("分析参数或来源元数据类型错误")
        expected=analysis_files(SolutionAnalysis(scenario,evaluation),demand_factor=projection["demand_factor"],capacity_factor=projection["capacity_factor"],target_utilization=projection["target_utilization"],source_run=report["source_run"])
        actual_data=dict(report)
        expected_data=json.loads(expected["analysis.json"])
        for key in ("created_at","software","engine_sha256","analysis_source_sha256"):
            actual_data.pop(key,None)
            expected_data.pop(key,None)
        if canonical_json(actual_data)!=canonical_json(expected_data):
            raise ValidationError("压力预测、通道指标或假设与重新计算不一致")
        for name in ("channels.csv","contributions.csv","pressure-sweep.csv"):
            file=folder/name
            if file.stat().st_size>MAX_EXPORT_BYTES or file.read_bytes()!=expected[name]:
                raise ValidationError(f"分析导出表与实际结果不一致：{name}")
        return dict(valid=True,scenario=scenario.id,channels=len(scenario.edges),routes=len(evaluation.routes),mode=report["mode"],engine_matches=report["engine_sha256"]==engine_hash(),analysis_source_matches=report["analysis_source_sha256"]==json.loads(expected["analysis.json"])["analysis_source_sha256"])
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError,OverflowError) as exc:
        if isinstance(exc,ValidationError):
            raise
        raise ValidationError(f"分析校验失败：{exc}") from exc
