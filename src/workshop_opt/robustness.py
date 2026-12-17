"""Held-out synthetic instances and paired demand perturbations; descriptive only."""
from dataclasses import replace
from pathlib import Path
from statistics import fmean
import hashlib,json
import numpy as np
from .domain import Flow,Genome,ValidationError,number
from .evaluation import Evaluator
from .io import canonical_json,scenario_hash,load_scenario
from .experiments import run_matrix,verified_matrix_folders
from .run_archive import write_run_archive
from .artifacts import engine_hash,_load_json,_json
from .analysis_artifacts import csv_bytes
from .result_validation import require

ASSUMPTIONS=[
    'New synthetic generation seeds are disjoint from the declared development seeds; no real-factory validation is implied.',
    'Each nominal representative keeps its machine assignment and alpha; paths are deterministically rerouted for every perturbed input, without reoptimization.',
    'Each directed demand receives an independent uniform factor in [1-fraction,1+fraction]; the same instance/sample uses identical factors for all methods.',
    'Scores use the perturbed input initial-layout scales and weight 0.5; compare within input before descriptive aggregation.',
    'Solver repetitions and paired shocks are correlated; counts and quantiles are descriptive, not independent samples or significance tests.',
]
FIELDS=['generation_seed','size','bottleneck','algorithm','solver_seed','run_id','sample','sample_seed','perturbed_input_sha256','distance','pressure','max_utilization','overloaded_edges','score']
SUMMARY_FIELDS=['size','bottleneck','algorithm','nominal_runs','perturbation_rows','mean_score','p90_score','mean_max_utilization','over_capacity_fraction']


def robustness_hash():
    return hashlib.sha256(Path(__file__).read_bytes().replace(b'\r\n',b'\n')).hexdigest()


def _seeds(values,label):
    require(type(values) is list and bool(values) and all(type(v) is int and 0<=v<=2**32-1 for v in values) and len(set(values))==len(values),label+' 必须是无重复的整数种子列表')


def validate_config(config):
    require(type(config) is dict and set(config)=={'generation_seeds','development_seeds','sizes','solver_seeds','budget','samples','fraction','shock_seed'},'鲁棒性配置字段不完整或含未知项')
    for key in ('generation_seeds','development_seeds','solver_seeds'):
        _seeds(config[key],key)
    require(not set(config['generation_seeds'])&set(config['development_seeds']),'评估种子不得与声明的开发种子重合')
    sizes=config['sizes']
    require(type(sizes) is list and sizes and all(type(n) is int and n in (6,12,20) for n in sizes) and len(set(sizes))==len(sizes),'评估规模需为 6/12/20 的无重复列表')
    require(type(config['samples']) is int and 1<=config['samples']<=100,'扰动样本数必须为 1～100 的整数')
    require(type(config['budget']) is int and 1<=config['budget']<=100000,'预算必须为 1～100000 的整数')
    require(type(config['shock_seed']) is int and 0<=config['shock_seed']<=2**32-1,'扰动种子无效')
    number(config['fraction'],'扰动幅度',nonnegative=True)
    require(config['fraction']<1,'扰动幅度必须小于 1')
    return config


def shock_seed(config,generation_seed,size,bottleneck,sample):
    return int(np.random.SeedSequence([config['shock_seed'],generation_seed,size,int(bottleneck),sample]).generate_state(1)[0])


def perturb_scenario(scenario,seed,fraction):
    number(fraction,'扰动幅度',nonnegative=True)
    require(fraction<1,'扰动幅度必须小于 1')
    require(type(seed) is int and 0<=seed<=2**32-1,'扰动种子无效')
    rng=np.random.default_rng(seed)
    return replace(scenario,flows=tuple(Flow(f.source,f.target,float(f.demand*rng.uniform(1-fraction,1+fraction))) for f in scenario.flows))


def _matrix_config(config,seed):
    return dict(kind='benchmark',seeds=config['solver_seeds'],budget=config['budget'],generation_seed=seed,sizes=config['sizes'])


def _inputs(config,output):
    from .scenarios import generate_scenario
    records=[]
    instances=output/'instances'
    require(instances.is_dir() and {p.name for p in instances.iterdir()}=={str(seed) for seed in config['generation_seeds']},'实例目录集合与鲁棒性配置不一致')
    for seed in config['generation_seeds']:
        require(_load_json(output/f'config-{seed}.json')==_matrix_config(config,seed),'保存的实例配置文件与声明配置不一致')
        directory=output/'instances'/str(seed)
        signature=_load_json(directory/'experiment.json')
        require(signature['config']==_matrix_config(config,seed),'名义实验配置与鲁棒性配置不一致')
        require(signature['engine_sha256']==engine_hash(),'名义实验来自不同评价引擎')
        folders=verified_matrix_folders(directory)
        for folder in folders:
            scenario=load_scenario(folder/'scenario.zip')
            result=_load_json(folder/'result.json')
            n=len(scenario.machines)
            bottleneck=scenario.id.endswith('-bottleneck')
            require(scenario_hash(scenario)==scenario_hash(generate_scenario(n,bottleneck,seed)),'名义场景与生成配置不一致')
            records.append((seed,n,bottleneck,folder,scenario,result))
    return records


def perturbation_rows(config,records):
    rows=[]
    cached={}
    for seed,n,bottleneck,folder,scenario,result in records:
        key=(seed,n,bottleneck)
        if key not in cached:
            values=[]
            for sample in range(config['samples']):
                sample_seed=shock_seed(config,seed,n,bottleneck,sample)
                perturbed=perturb_scenario(scenario,sample_seed,config['fraction'])
                evaluator=Evaluator(perturbed,cache_size=32)
                base=evaluator.evaluate(perturbed.initial_genome())
                values.append((sample_seed,scenario_hash(perturbed),evaluator,base))
            cached[key]=values
        genome=Genome(tuple(result['best']['genome']['order']),result['best']['genome']['alpha_index'])
        for sample,(sample_seed,input_hash,evaluator,base) in enumerate(cached[key]):
            ev=evaluator.evaluate(genome)
            score=.5*ev.distance/(base.distance or 1.)+.5*ev.pressure/(base.pressure or 1.)
            rows.append(dict(generation_seed=seed,size=n,bottleneck=bottleneck,algorithm=result['algorithm'],solver_seed=result['seed'],run_id=folder.name,sample=sample,sample_seed=sample_seed,perturbed_input_sha256=input_hash,distance=ev.distance,pressure=ev.pressure,max_utilization=ev.max_utilization,overloaded_edges=ev.overloaded_edges,score=score))
    return sorted(rows,key=lambda r:(r['generation_seed'],r['size'],r['bottleneck'],r['algorithm'],r['solver_seed'],r['run_id'],r['sample']))


def _percentile(values,p):
    values=sorted(values)
    index=(len(values)-1)*p
    low=int(index)
    high=min(low+1,len(values)-1)
    return values[low]+(values[high]-values[low])*(index-low)


def summary_rows(rows):
    groups={}
    for row in rows:
        groups.setdefault((row['size'],row['bottleneck'],row['algorithm']),[]).append(row)
    return [dict(size=n,bottleneck=b,algorithm=a,nominal_runs=len({(r['generation_seed'],r['run_id']) for r in items}),perturbation_rows=len(items),mean_score=fmean(r['score'] for r in items),p90_score=_percentile([r['score'] for r in items],.9),mean_max_utilization=fmean(r['max_utilization'] for r in items),over_capacity_fraction=fmean(r['max_utilization']>1+1e-12 for r in items)) for (n,b,a),items in sorted(groups.items())]


def _signature(config):
    return dict(config=config,engine_sha256=engine_hash(),robustness_source_sha256=robustness_hash(),assumptions=ASSUMPTIONS)


def run_robustness(config,output,workers=4):
    validate_config(config)
    require(type(workers) is int and 1<=workers<=16,'workers 必须为 1～16')
    output=Path(output)
    signature=_signature(config)
    target=output/'robustness.json'
    if target.exists():
        require(_load_json(target)==signature,'已有鲁棒性实验配置或源码不同，请使用新目录')
    else:
        require(not output.exists() or not any(output.iterdir()),'鲁棒性输出目录已非空')
        output.mkdir(parents=True,exist_ok=True)
        target.write_bytes(_json(signature))
    for seed in config['generation_seeds']:
        cfg=output/f'config-{seed}.json'
        cfg.write_bytes(_json(_matrix_config(config,seed)))
        run_matrix(cfg,output/'instances'/str(seed),workers)
        write_run_archive(output/'instances'/str(seed))
    records=_inputs(config,output)
    rows=perturbation_rows(config,records)
    (output/'perturbations.json').write_bytes(_json(rows))
    (output/'perturbations.csv').write_bytes(csv_bytes(rows,FIELDS))
    (output/'summary.csv').write_bytes(csv_bytes(summary_rows(rows),SUMMARY_FIELDS))
    return verify_robustness(output)


def verify_robustness(output):
    output=Path(output)
    try:
        signature=_load_json(output/'robustness.json')
        config=validate_config(signature['config'])
        require(signature==_signature(config),'鲁棒性假设、引擎或源码身份不一致')
        records=_inputs(config,output)
        rows=perturbation_rows(config,records)
        require(canonical_json(_load_json(output/'perturbations.json'))==canonical_json(rows),'扰动结果与配对复算不一致')
        require((output/'perturbations.csv').read_bytes()==csv_bytes(rows,FIELDS),'扰动CSV与复算不一致')
        require((output/'summary.csv').read_bytes()==csv_bytes(summary_rows(rows),SUMMARY_FIELDS),'鲁棒性汇总与复算不一致')
        proof=dict(valid=True,nominal_runs=len(records),perturbation_evaluations=len(rows),paired_shocks=True,development_seeds_disjoint=True,engine_sha256=engine_hash(),robustness_source_sha256=robustness_hash())
        (output/'validation.json').write_bytes(_json(proof))
        return proof
    except (OSError,KeyError,TypeError,ValueError,AttributeError,OverflowError) as exc:
        if isinstance(exc,ValidationError):
            raise
        raise ValidationError(f'鲁棒性实验校验失败：{exc}') from exc
