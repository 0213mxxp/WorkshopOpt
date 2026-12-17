"""Semantic checks for saved optimization records (not authentication)."""
from math import isfinite,isclose
from .domain import Genome,ValidationError
from .evaluation import Evaluator
from .io import canonical_json
from .algorithms.search import validate_search_parameters
from .algorithms.common import dominates


def require(condition,message):
    if not condition:
        raise ValidationError(message)


def finite(value,label):
    require(type(value) in (int,float) and isfinite(value) and value>=0,f"{label} 必须为非负有限数值")
    return float(value)


def same(a,b):
    return isclose(float(a),float(b),rel_tol=1e-12,abs_tol=1e-12)


def read_genome(value,scenario):
    require(isinstance(value,dict) and set(value)=={"order","alpha_index"},"方案编码字段不完整")
    order=value["order"]
    alpha=value["alpha_index"]
    n=len(scenario.machines)
    require(isinstance(order,(list,tuple)) and len(order)==n and all(type(i) is int for i in order) and set(order)==set(range(n)),"方案必须是完整整数排列")
    require(type(alpha) is int and 0<=alpha<5,"路由参数索引无效")
    require(all(scenario.fits(m,k) for k,m in enumerate(order)),"方案的设备尺寸不可行")
    return Genome(tuple(order),alpha)


def validate_result(scenario,data,metadata):
    require(isinstance(data,dict) and isinstance(metadata,dict),"结果和元数据必须为 JSON 对象")
    config=data["config"]
    require(isinstance(config,dict) and set(config)=={"population","mutation_rate","weight","fixed_alpha"},"搜索配置字段不完整")
    validate_search_parameters(data["algorithm"],seed=data["seed"],budget=data["budget"],**config)
    require(isinstance(metadata.get("config"),dict) and set(metadata["config"])==set(config),"元数据搜索配置字段不完整")
    validate_search_parameters(metadata["algorithm"],seed=metadata["seed"],budget=metadata["budget"],**metadata["config"])
    for field in ("algorithm","seed","budget","config"):
        require(metadata[field]==data[field],f"元数据与结果的 {field} 不一致")
    require(metadata["schema_version"]=="1.0" and metadata["scenario_id"]==scenario.id and metadata["data_source"]==scenario.data_source,"元数据的场景身份不一致")
    engine=metadata["engine_sha256"]
    require(isinstance(engine,str) and len(engine)==64 and all(c in "0123456789abcdef" for c in engine),"计算引擎哈希格式无效")
    finite(data["elapsed_s"],"运行用时")
    count=data["evaluations"]
    require(type(count) is int and 1<=count<=data["budget"],"实际评价次数无效")
    history=data["history"]
    require(isinstance(history,list) and len(history)==count,"评价历史长度不一致")
    require(isinstance(data["pareto"],list) and data["pareto"],"非支配档案不能为空")
    evaluator=Evaluator(scenario)
    baseline=evaluator.evaluate(scenario.initial_genome())
    require(read_genome(data["baseline"]["genome"],scenario)==baseline.genome,"基准必须是输入初始布局和最短路")
    scales=(baseline.distance or 1.0,baseline.pressure or 1.0)
    require(isinstance(data["scales"],(list,tuple)) and len(data["scales"])==2 and all(type(v) in (int,float) and isfinite(v) and v>0 for v in data["scales"]),"归一化尺度无效")
    require(tuple(data["scales"])==scales,"归一化尺度与初始基准不一致")
    weight=config["weight"]
    def score(distance,pressure):
        return weight*distance/scales[0]+(1-weight)*pressure/scales[1]
    known={}
    saved=[data["baseline"],data["best"],*data["pareto"]]
    for value in saved:
        genome=read_genome(value["genome"],scenario)
        actual=evaluator.evaluate(genome)
        require(canonical_json(actual.as_dict())==canonical_json(value),"保存的指标、路径或流量与重新计算不一致")
        known[genome]=actual.objectives
    finite(data["best_score"],"最佳综合目标")
    finite(data["baseline_score"],"基准综合目标")
    require(same(data["best_score"],score(data["best"]["distance"],data["best"]["pressure"])) and same(data["baseline_score"],score(baseline.distance,baseline.pressure)),"综合目标与权重/物理指标不一致")
    front=[]
    witnessed=set()
    running=float("inf")
    for k,row in enumerate(history,1):
        require(isinstance(row,dict) and type(row.get("evaluation")) is int and row["evaluation"]==k,"评价历史编号不连续")
        genome=read_genome(dict(order=row["order"],alpha_index=row["alpha_index"]),scenario)
        point=(finite(row["distance"],"历史距离"),finite(row["pressure"],"历史压力"))
        if k>1 and config["fixed_alpha"] is not None:
            require(genome.alpha_index==config["fixed_alpha"],"历史路由参数与固定路由配置不一致")
        if k==1:
            require(genome==baseline.genome and point==baseline.objectives,"第一条评价历史必须对应初始基准")
        if genome in known:
            require(point==known[genome],"历史目标与保存方案不一致")
        if k in {1,(count//2)+1,count}:
            require(point==evaluator.evaluate(genome).objectives,"抽查的历史目标与重新计算不一致")
        witnessed.add(genome)
        running=min(running,score(*point))
        finite(row["best_score"],"历史最佳综合目标")
        require(same(row["best_score"],running),"历史最佳综合目标与候选评价不一致")
        if not any(dominates(p,point) or p==point for p in front):
            front=[p for p in front if not dominates(point,p)]+[point]
    require(same(running,data["best_score"]),"最终代表不是历史最佳综合目标")
    require(all(read_genome(v["genome"],scenario) in witnessed for v in saved),"保存方案未出现在评价历史中")
    archive=[(v["distance"],v["pressure"]) for v in data["pareto"]]
    require(len(set(archive))==len(archive) and set(archive)==set(front),"非支配档案与评价历史不一致")
    best=(data["best"]["distance"],data["best"]["pressure"])
    require(not any(dominates(p,best) for p in archive),"综合代表被其他已发现方案支配")
    if data["algorithm"]=="baseline":
        require(count==1 and data["stop_reason"]=="baseline","基准运行的停止原因/次数不一致")
    elif data["budget"]==1:
        require(count==1 and data["stop_reason"]=="budget","预算耗尽记录不一致")
    elif not evaluator.demands:
        require(count==1 and data["stop_reason"]=="zero_demand","零需求停止记录不一致")
    elif data["algorithm"]=="greedy":
        require(count==2 and data["stop_reason"]=="deterministic","贪心运行次数不一致")
    else:
        require(count==data["budget"] and data["stop_reason"]=="budget","搜索未满足声明的评价预算")
    return len(saved)
