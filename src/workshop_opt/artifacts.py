"""Canonical run exports and independent integrity/semantic verification."""
import csv
from datetime import datetime
from zoneinfo import ZoneInfo
import hashlib
import importlib
import importlib.metadata
import io
import json
from pathlib import Path
import platform
import zipfile
from . import __version__
from .domain import ValidationError
from .io import scenario_zip,load_scenario,scenario_hash

EXPORT_FILES={"scenario.zip","result.json","layout.csv","routes.json","metrics.csv","history.csv"}
MAX_EXPORT_BYTES=128*1024**2


def engine_hash():
    base=Path(__file__).parent
    files=[base/name for name in ("domain.py","io.py","zip_utils.py","scenarios.py","routing.py","evaluation.py")]
    files+=sorted((base/"algorithms").glob("*.py"))
    digest=hashlib.sha256()
    for file in files:
        digest.update(file.name.encode())
        digest.update(file.read_bytes().replace(b"\r\n",b"\n"))
    return digest.hexdigest()


def software_versions():
    values={"python":platform.python_version(),"workshop-opt":__version__}
    for name in ("numpy","pandas","matplotlib","streamlit","plotly"):
        try:
            version=importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            version=None
        if not isinstance(version,str) or not version:
            try:
                version=getattr(importlib.import_module(name),"__version__","unavailable")
            except ImportError:
                version="unavailable"
        values[name]=version
    return values


def _json(data):
    return json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False).encode("utf-8")


def _csv(rows,fields):
    stream=io.StringIO(newline="")
    writer=csv.DictWriter(stream,fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


def _derived_files(scenario,data):
    best=data["best"]
    layout=[dict(slot_id=s.id,machine_id=scenario.machines[m].id,x_m=float(s.x),y_m=float(s.y),width_m=float(s.width),height_m=float(s.height)) for s,m in zip(scenario.slots,best["genome"]["order"])]
    metrics=dict(distance=best["distance"],pressure=best["pressure"],max_utilization=best["max_utilization"],overloaded_edges=best["overloaded_edges"],excess_tasks=best["excess_tasks"],score=data["best_score"],evaluations=data["evaluations"],elapsed_s=data["elapsed_s"])
    routes=[{key:route[key] for key in ("source","target","demand","nodes","edges","distance")} for route in best["routes"]]
    history=[dict(row,order=json.dumps(row["order"])) for row in data["history"]]
    return {"layout.csv":_csv(layout,["slot_id","machine_id","x_m","y_m","width_m","height_m"]),"routes.json":_json(routes),"metrics.csv":_csv([metrics],list(metrics)),"history.csv":_csv(history,["evaluation","distance","pressure","best_score","alpha_index","order"])}


def run_files(scenario,result):
    data=result.as_dict()
    files={"scenario.zip":scenario_zip(scenario),"result.json":_json(data),**_derived_files(scenario,data)}
    metadata=dict(schema_version="1.0",created_at=datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),scenario_id=scenario.id,input_sha256=scenario_hash(scenario),engine_sha256=engine_hash(),data_source=scenario.data_source,software=software_versions(),algorithm=result.algorithm,seed=result.seed,budget=result.budget,config=result.config,objective_definitions={"distance":"sum(tasks_per_hour * path_length_m)","pressure":"sum((bidirectional_load / capacity)^2)"},file_sha256={name:hashlib.sha256(value).hexdigest() for name,value in files.items()})
    files["metadata.json"]=_json(metadata)
    return files


def save_run(scenario,result,folder):
    folder=Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise ValidationError(f"结果目录已非空，拒绝覆盖：{folder}")
    # Construct every payload first, before creating an incomplete run directory.
    files=run_files(scenario,result)
    folder.mkdir(parents=True,exist_ok=True)
    for name,content in files.items():
        temporary=folder/(name+".tmp")
        temporary.write_bytes(content)
        temporary.replace(folder/name)
    return folder


def solution_zip(scenario,result):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w",zipfile.ZIP_DEFLATED) as z:
        for name,content in run_files(scenario,result).items():
            z.writestr(name,content)
    return stream.getvalue()


def _load_json(file,limit=MAX_EXPORT_BYTES):
    if file.stat().st_size>limit:
        raise ValidationError("结果 JSON 文件超出大小限制")
    def invalid(value):
        raise ValidationError(f"JSON 不允许非有限常量：{value}")
    return json.loads(file.read_text(encoding="utf-8"),parse_constant=invalid)


def verify_run(folder):
    from .result_validation import validate_result,require
    folder=Path(folder)
    try:
        metadata=_load_json(folder/"metadata.json",64*1024)
        require(isinstance(metadata,dict),"元数据必须是 JSON 对象")
        hashes=metadata["file_sha256"]
        require(isinstance(hashes,dict) and set(hashes)==EXPORT_FILES,"结果清单字段或类型不一致")
        for name,digest in hashes.items():
            require(isinstance(digest,str) and len(digest)==64 and all(c in "0123456789abcdef" for c in digest),"文件校验值格式无效")
            file=folder/name
            require(file.stat().st_size<=MAX_EXPORT_BYTES,"结果文件超出大小限制")
            actual=hashlib.sha256()
            with file.open("rb") as source:
                for block in iter(lambda:source.read(1024*1024),b""):
                    actual.update(block)
            require(actual.hexdigest()==digest,f"文件完整性校验失败：{name}")
        scenario=load_scenario(folder/"scenario.zip")
        require(scenario_hash(scenario)==metadata["input_sha256"],"输入场景哈希不一致")
        result=_load_json(folder/"result.json")
        count=validate_result(scenario,result,metadata)
        for name,expected in _derived_files(scenario,result).items():
            require((folder/name).read_bytes()==expected,f"导出文件与实际方案/历史不一致：{name}")
        return dict(scenario=scenario.id,verified_solutions=count,input_sha256=scenario_hash(scenario),engine_matches=metadata["engine_sha256"]==engine_hash(),valid=True)
    except (OSError,KeyError,TypeError,ValueError,AttributeError,OverflowError,RecursionError) as exc:
        if isinstance(exc,ValidationError):
            raise
        raise ValidationError(f"结果校验失败：{exc}") from exc
