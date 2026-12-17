"""Reproducible relocation-budget comparisons on one explicitly changed input."""
from pathlib import Path
import json
from .scenarios import generate_scenario
from .planning import prepare_plan
from .planning_search import optimize_plan
from .planning_artifacts import save_plan,verify_plan,planning_hash,comparison_rows
from .artifacts import _json,_load_json,engine_hash
from .analysis_artifacts import csv_bytes
from .io import scenario_hash
from .result_validation import require
from .domain import ValidationError

FIELDS=['limit','solver_seed','budget','evaluations','moved_machines','distance','pressure','max_utilization','score']


def _definition(config):
    allowed={'size','bottleneck','generation_seed','algorithm','budget','solver_seeds','limits','changes'}
    require(type(config) is dict and set(config)==allowed,'搬迁实验配置字段不完整或含未知项')
    require(type(config['bottleneck']) is bool,'瓶颈标记必须为布尔值')
    require(type(config['solver_seeds']) is list and config['solver_seeds'] and all(type(s) is int and 0<=s<=2**32-1 for s in config['solver_seeds']) and len(set(config['solver_seeds']))==len(config['solver_seeds']),'搬迁实验种子无效')
    source=generate_scenario(config['size'],config['bottleneck'],config['generation_seed'])
    limits=config['limits']
    require(type(limits) is list and limits and all(k is None or type(k) is int and 0<=k<=len(source.machines) for k in limits) and len(set(limits))==len(limits),'搬迁实验上限无效或重复')
    require(type(config['changes']) is dict and 'max_moves' not in config['changes'],'变化配置不应重复定义搬迁上限')
    from .algorithms.search import validate_search_parameters
    for seed in config['solver_seeds']:
        validate_search_parameters(config['algorithm'],seed=seed,budget=config['budget'])
    for k in limits:
        prepare_plan(source,dict(config['changes'],max_moves=k))
    signature=dict(config=config,source_sha256=scenario_hash(source),engine_sha256=engine_hash(),planning_source_sha256=planning_hash(),note='Paired seeds and budgets; heuristic results need not be monotone in the relocation limit. K counts machines, not swaps.')
    return source,signature


def _folder(output,limit,seed):
    return output/'plans'/f"moves-{'free' if limit is None else limit}-seed-{seed}"


def run_tradeoff(config,output):
    source,signature=_definition(config)
    output=Path(output)
    target=output/'tradeoff.json'
    if target.exists():
        require(_load_json(target)==signature,'搬迁实验配置或源码不同，请使用新目录')
    else:
        require(not output.exists() or not any(output.iterdir()),'搬迁输出目录已非空')
        output.mkdir(parents=True,exist_ok=True)
        target.write_bytes(_json(signature))
    for limit in config['limits']:
        for seed in config['solver_seeds']:
            folder=_folder(output,limit,seed)
            if folder.exists():
                verify_plan(folder)
            else:
                problem=prepare_plan(source,dict(config['changes'],max_moves=limit))
                result=optimize_plan(problem,config['algorithm'],seed=seed,budget=config['budget'])
                save_plan(problem,result,folder)
            print(f'validated relocation limit={limit}, seed={seed}',flush=True)
    rows=_rows(config,output,source)
    (output/'comparison.csv').write_bytes(csv_bytes(rows,FIELDS))
    return verify_tradeoff(output)


def _rows(config,output,source):
    expected={_folder(output,k,s).name for k in config['limits'] for s in config['solver_seeds']}
    require((output/'plans').is_dir() and {p.name for p in (output/'plans').iterdir()}==expected,'搬迁运行集合与配置不一致')
    rows=[]
    for limit in config['limits']:
        problem=prepare_plan(source,dict(config['changes'],max_moves=limit))
        for seed in config['solver_seeds']:
            folder=_folder(output,limit,seed)
            info=verify_plan(folder)
            require(info['engine_matches'] and info['planning_source_matches'],'搬迁运行来自不同源码')
            require(_load_json(folder/'changes.json')==problem.request,'搬迁运行约束/修改与声明任务不一致')
            require(info['source_sha256']==scenario_hash(source),'搬迁运行的原输入不一致')
            result=_load_json(folder/'result.json')
            require(result['seed']==seed and result['budget']==config['budget'] and result['algorithm']==config['algorithm'],'搬迁运行搜索配置不一致')
            require(result['config']==dict(population=40,mutation_rate=.15,weight=.5,fixed_alpha=None),'搬迁运行使用了未声明的算法参数')
            ev=result['best']
            rows.append(dict(limit='unlimited' if limit is None else limit,solver_seed=seed,budget=result['budget'],evaluations=result['evaluations'],moved_machines=info['moved_machines'],distance=ev['distance'],pressure=ev['pressure'],max_utilization=ev['max_utilization'],score=result['best_score']))
    return rows


def verify_tradeoff(output):
    output=Path(output)
    try:
        actual=_load_json(output/'tradeoff.json')
        source,signature=_definition(actual['config'])
        require(actual==signature,'搬迁实验身份不一致')
        rows=_rows(actual['config'],output,source)
        require((output/'comparison.csv').read_bytes()==csv_bytes(rows,FIELDS),'搬迁汇总与复算不一致')
        proof=dict(valid=True,plans=len(rows),all_histories_constrained=True,engine_sha256=engine_hash(),planning_source_sha256=planning_hash())
        (output/'validation.json').write_bytes(_json(proof))
        return proof
    except (OSError,KeyError,TypeError,ValueError,AttributeError,OverflowError) as exc:
        if isinstance(exc,ValidationError):
            raise
        raise ValidationError(f'搬迁实验核验失败：{exc}') from exc
