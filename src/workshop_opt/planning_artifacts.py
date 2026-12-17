"""Self-contained constrained plans with semantic replay, not authentication."""
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import hashlib,io,json,zipfile
from .artifacts import run_files,verify_run,EXPORT_FILES,engine_hash,software_versions,_json,_load_json,MAX_EXPORT_BYTES
from .analysis_artifacts import csv_bytes
from .domain import Genome,ValidationError
from .evaluation import Evaluator
from .io import scenario_zip,scenario_hash,load_scenario,canonical_json
from .planning import prepare_plan,move_rows
from .result_validation import require,validate_result

PLAN_FILES=EXPORT_FILES|{'metadata.json','source.zip','changes.json','comparison.csv','moves.csv'}
ASSUMPTIONS=[
    'Synthetic inputs remain synthetic; user edits do not imply factory deployment.',
    'Relocation is the number of machines changing their reference slots, not the number of swaps or monetary cost.',
    'Reference layouts are rerouted under the changed demands/capacities; this is not the fixed-route pressure projection.',
    'Hard constraints apply to every evaluated genome; the search is heuristic and does not prove a global optimum.',
    'Positive-demand inputs require all candidate slots to be connected, including unused transport pairs.',
]


def planning_hash():
    digest=hashlib.sha256()
    for name in ('planning.py','planning_search.py','planning_artifacts.py'):
        file=Path(__file__).parent/name
        digest.update(name.encode())
        digest.update(file.read_bytes().replace(b'\r\n',b'\n'))
    return digest.hexdigest()


def comparison_rows(problem,result):
    data=result.as_dict() if hasattr(result,'as_dict') else result
    before=Evaluator(problem.source).evaluate(problem.reference_genome)
    after=Evaluator(problem.scenario).evaluate(problem.reference_genome)
    best=Evaluator(problem.scenario).evaluate(Genome(tuple(data['best']['genome']['order']),data['best']['genome']['alpha_index']))
    return [dict(state=state,distance=ev.distance,pressure=ev.pressure,max_utilization=ev.max_utilization,overloaded_edges=ev.overloaded_edges,moved_machines=problem.constraints.moved(ev.genome.order)) for state,ev in [('reference_before',before),('reference_after_rerouting',after),('reoptimized',best)]]


def _comparison(problem,result):
    return csv_bytes(comparison_rows(problem,result),['state','distance','pressure','max_utilization','overloaded_edges','moved_machines'])


def _moves(problem,result):
    data=result.as_dict() if hasattr(result,'as_dict') else result
    return csv_bytes(move_rows(problem,tuple(data['best']['genome']['order'])),['machine_id','from_slot','to_slot'])


def _validate_history(problem,result):
    evaluator=Evaluator(problem.scenario)
    for row in result['history']:
        genome=Genome(tuple(row['order']),row['alpha_index'])
        problem.constraints.validate_order(genome.order)
        require(evaluator.evaluate(genome).objectives==(row['distance'],row['pressure']),"规划历史指标与逐条复算不一致")
    for value in [result['baseline'],result['best'],*result['pareto']]:
        problem.constraints.validate_order(tuple(value['genome']['order']))


def planning_files(problem,result):
    files=run_files(problem.scenario,result)
    data=json.loads(files['result.json'])
    validate_result(problem.scenario,data,json.loads(files['metadata.json']))
    _validate_history(problem,data)
    files.update({'source.zip':scenario_zip(problem.source),'changes.json':_json(problem.request),'comparison.csv':_comparison(problem,result),'moves.csv':_moves(problem,result)})
    manifest=dict(planning_schema_version='1.0',created_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),source_sha256=scenario_hash(problem.source),changed_sha256=scenario_hash(problem.scenario),engine_sha256=engine_hash(),planning_source_sha256=planning_hash(),software=software_versions(),request=problem.request,assumptions=ASSUMPTIONS,file_sha256={name:hashlib.sha256(raw).hexdigest() for name,raw in files.items()})
    files['planning.json']=_json(manifest)
    return files


def planning_zip(problem,result):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as z:
        for name,raw in planning_files(problem,result).items():
            z.writestr(name,raw)
    return stream.getvalue()


def save_plan(problem,result,folder):
    folder=Path(folder)
    require(not folder.exists() or not any(folder.iterdir()),"规划输出目录已非空，拒绝覆盖")
    files=planning_files(problem,result)
    folder.mkdir(parents=True,exist_ok=True)
    for name,raw in files.items():
        (folder/name).write_bytes(raw)
    return folder


def verify_plan(folder):
    folder=Path(folder)
    try:
        manifest=_load_json(folder/'planning.json',4*1024**2)
        require(manifest['planning_schema_version']=='1.0',"规划包版本无效")
        hashes=manifest['file_sha256']
        require(type(hashes) is dict and set(hashes)==PLAN_FILES,"规划文件清单不完整或含未知项")
        for name,digest in hashes.items():
            p=folder/name
            require(p.stat().st_size<=MAX_EXPORT_BYTES,"规划文件过大")
            require(type(digest) is str and hashlib.sha256(p.read_bytes()).hexdigest()==digest,f"规划文件校验失败：{name}")
        source=load_scenario(folder/'source.zip')
        change=_load_json(folder/'changes.json',4*1024**2)
        problem=prepare_plan(source,change)
        require(canonical_json(change)==canonical_json(problem.request)==canonical_json(manifest['request']),"规划请求不是规范格式或与清单不一致")
        require(manifest['source_sha256']==scenario_hash(source),"规划原输入身份不一致")
        actual=load_scenario(folder/'scenario.zip')
        require(scenario_hash(problem.scenario)==scenario_hash(actual)==manifest['changed_sha256'],"变更场景与请求重建不一致")
        require(manifest['assumptions']==ASSUMPTIONS,"规划假设不一致")
        info=verify_run(folder)
        meta=_load_json(folder/'metadata.json',64*1024)
        require(manifest['engine_sha256']==meta['engine_sha256'],"规划与运行的引擎身份不一致")
        result=_load_json(folder/'result.json')
        _validate_history(problem,result)
        require((folder/'comparison.csv').read_bytes()==_comparison(problem,result),"规划比较表与重算不一致")
        require((folder/'moves.csv').read_bytes()==_moves(problem,result),"搬迁清单与方案不一致")
        return dict(valid=True,engine_matches=info['engine_matches'],planning_source_matches=manifest['planning_source_sha256']==planning_hash(),history_recomputed=len(result['history']),moved_machines=problem.constraints.moved(tuple(result['best']['genome']['order'])),max_moves=problem.request['max_moves'],source_sha256=manifest['source_sha256'],changed_sha256=manifest['changed_sha256'])
    except (OSError,KeyError,TypeError,ValueError,AttributeError,OverflowError,RecursionError) as exc:
        if isinstance(exc,ValidationError):
            raise
        raise ValidationError(f"规划校验失败：{exc}") from exc
