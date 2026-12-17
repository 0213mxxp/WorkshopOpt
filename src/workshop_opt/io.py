"""Canonical input format and bounded ZIP import (never extracts files)."""
import csv
import hashlib
import io
import json
from pathlib import Path
import zipfile
from .domain import Scenario, Machine, Slot, Node, Edge, Flow, ValidationError, number
from .zip_utils import read_member

MAX_BYTES = 4 * 1024 * 1024
FILES = {"scenario.json", "machines.csv", "flows.csv"}


def canonical_json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def scenario_hash(scenario):
    return hashlib.sha256(canonical_json(scenario.as_dict()).encode("utf-8")).hexdigest()


def from_dict(data):
    try:
        values = dict(data)
        values["machines"] = tuple(Machine(**m) for m in values["machines"])
        values["slots"] = tuple(Slot(**s) for s in values["slots"])
        values["nodes"] = tuple(Node(**n) for n in values["nodes"])
        values["edges"] = tuple(Edge(**e) for e in values["edges"])
        values["flows"] = tuple(Flow(**f) for f in values["flows"])
        values["initial_assignment"] = tuple(values["initial_assignment"])
        return Scenario(**values)
    except (KeyError,TypeError,ValueError,OverflowError) as exc:
        if isinstance(exc,ValidationError):
            raise
        raise ValidationError(f"输入字段或类型错误：{exc}") from exc


def _csv_bytes(rows, fields):
    text = io.StringIO(newline="")
    writer = csv.DictWriter(text,fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue().encode("utf-8-sig")


def scenario_zip(scenario):
    data = scenario.as_dict()
    machines,flows = data.pop("machines"),data.pop("flows")
    machine_rows = [dict(machine_id=m["id"],name=m["name"],width_m=m["width"],height_m=m["height"]) for m in machines]
    flow_rows = [dict(from_machine=f["source"],to_machine=f["target"],tasks_per_hour=f["demand"]) for f in flows]
    stream = io.BytesIO()
    with zipfile.ZipFile(stream,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("scenario.json",json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False))
        z.writestr("machines.csv",_csv_bytes(machine_rows,["machine_id","name","width_m","height_m"]))
        z.writestr("flows.csv",_csv_bytes(flow_rows,["from_machine","to_machine","tasks_per_hour"]))
    return stream.getvalue()


def _read_csv(raw,fields,limit):
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    names=reader.fieldnames
    if names is None or len(names)!=len(fields) or set(names)!=set(fields):
        raise ValidationError("CSV 必须包含唯一、完整的标准列名")
    rows=[]
    for row in reader:
        if None in row or any(value is None for value in row.values()):
            raise ValidationError("CSV 每行字段数量必须与表头一致")
        rows.append(row)
        if len(rows)>limit:
            raise ValidationError("CSV 数据行数超出限制")
    return rows


def load_scenario(source):
    try:
        if isinstance(source,(str,Path)):
            p = Path(source)
            if p.stat().st_size > MAX_BYTES:
                raise ValidationError("场景文件超过 4 MB 限制")
            raw = p.read_bytes()
            if p.suffix.lower() == ".json":
                return from_dict(json.loads(raw.decode("utf-8-sig")))
        else:
            raw = bytes(source)
        if len(raw) > MAX_BYTES:
            raise ValidationError("场景文件超过 4 MB 限制")
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            members = z.infolist()
            names = [i.filename for i in members]
            if len(names) != 3 or set(names) != FILES or len(set(n.casefold() for n in names)) != len(names):
                raise ValidationError("ZIP 必须且只能包含 scenario.json、machines.csv、flows.csv 三个根文件")
            if sum(i.file_size for i in members) > MAX_BYTES:
                raise ValidationError("ZIP 解压内容超过 4 MB 限制")
            data = json.loads(read_member(z,"scenario.json",MAX_BYTES).decode("utf-8-sig"))
            machines = _read_csv(read_member(z,"machines.csv",MAX_BYTES),["machine_id","name","width_m","height_m"],40)
            flows = _read_csv(read_member(z,"flows.csv",MAX_BYTES),["from_machine","to_machine","tasks_per_hour"],1600)
            data["machines"] = [dict(id=m["machine_id"],name=m["name"],width=float(m["width_m"]),height=float(m["height_m"])) for m in machines]
            data["flows"] = [dict(source=f["from_machine"],target=f["to_machine"],demand=float(f["tasks_per_hour"])) for f in flows]
            return from_dict(data)
    except (zipfile.BadZipFile,csv.Error,UnicodeError,KeyError,TypeError,ValueError,RuntimeError,OSError,OverflowError,RecursionError) as exc:
        if isinstance(exc,ValidationError):
            raise
        raise ValidationError(f"场景读取失败：{exc}") from exc
