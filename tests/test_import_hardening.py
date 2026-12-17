import io
import struct
import zipfile
import zlib
from dataclasses import replace
import pytest
from workshop_opt.domain import ValidationError, Flow
from workshop_opt.io import load_scenario,scenario_zip,scenario_hash
from workshop_opt.scenarios import generate_scenario
from workshop_opt.algorithms import optimize
from workshop_opt.artifacts import save_run,verify_run


def rewrite(updates):
    original=scenario_zip(generate_scenario(6))
    stream=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(original)) as src,zipfile.ZipFile(stream,"w",zipfile.ZIP_DEFLATED) as dst:
        for name in src.namelist():
            dst.writestr(name,updates.get(name,src.read(name)))
    return stream.getvalue()


@pytest.mark.parametrize("csv",[b"WRONG_HEADER\n",b"from_machine,to_machine,tasks_per_hour,tasks_per_hour\nM01,M02,-999,5\n",b"from_machine,to_machine,tasks_per_hour\nM01,M02,5,discarded\n"])
def test_demand_csv_requires_unique_exact_columns(csv):
    with pytest.raises(ValidationError):
        load_scenario(rewrite({"flows.csv":csv}))


def test_declared_zip_sizes_cannot_hide_extra_decompressed_bytes():
    with zipfile.ZipFile(io.BytesIO(scenario_zip(generate_scenario(6)))) as z:
        contents={name:z.read(name) for name in z.namelist()}
    prefix=contents["scenario.json"]
    contents["scenario.json"]=prefix+b" "*(8*1024*1024)
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w",zipfile.ZIP_DEFLATED) as z:
        for name,content in contents.items():
            z.writestr(name,content)
    raw=bytearray(stream.getvalue())
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        info=z.getinfo("scenario.json")
        central=z.start_dir
    struct.pack_into("<I",raw,info.header_offset+14,zlib.crc32(prefix))
    struct.pack_into("<I",raw,info.header_offset+22,len(prefix))
    while raw[central:central+4]==b"PK\x01\x02":
        n,e,c=struct.unpack_from("<HHH",raw,central+28)
        if raw[central+46:central+46+n]==b"scenario.json":
            struct.pack_into("<I",raw,central+16,zlib.crc32(prefix))
            struct.pack_into("<I",raw,central+24,len(prefix))
            break
        central+=46+n+e+c
    with pytest.raises(ValidationError):
        load_scenario(raw)


def test_corrupt_deflate_is_validation_error():
    raw=bytearray(scenario_zip(generate_scenario(6)))
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        offset=z.getinfo("scenario.json").header_offset
    name,extra=struct.unpack_from("<HH",raw,offset+26)
    raw[offset+30+name+extra] |= 0b110
    with pytest.raises(ValidationError):
        load_scenario(raw)


def test_nested_json_is_validation_error():
    with pytest.raises(ValidationError):
        load_scenario(rewrite({"scenario.json":("["*1200+"0"+"]"*1200).encode()}))


def test_public_reordered_and_duplicate_flows_roundtrip(tmp_path):
    original=generate_scenario(6)
    reversed_scenario=replace(original,flows=tuple(reversed(original.flows)))
    assert scenario_hash(reversed_scenario)==scenario_hash(load_scenario(scenario_zip(reversed_scenario)))
    flow=original.flows[0]
    duplicate=replace(original,flows=(Flow(flow.source,flow.target,flow.demand/2),Flow(flow.source,flow.target,flow.demand/2),*original.flows[1:]))
    assert scenario_hash(duplicate)==scenario_hash(original)
    save_run(reversed_scenario,optimize(reversed_scenario,"sa",budget=5),tmp_path/"own")
    assert verify_run(tmp_path/"own")["valid"]



@pytest.mark.parametrize("kwargs",[dict(n=True),dict(seed=-1),dict(seed=True)])
def test_generator_rejects_invalid_types_before_rng(kwargs):
    with pytest.raises(ValidationError):
        generate_scenario(**kwargs)


def test_invalid_cli_generation_seed_returns_actionable_error(tmp_path,capsys):
    from workshop_opt.cli import main
    assert main(["generate","--seed","-1","--out",str(tmp_path/"inputs")])==2
    assert "Error:" in capsys.readouterr().err
