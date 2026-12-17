from ..domain import Genome, ValidationError, number
from .common import Context
from .single import run_sa, run_ga, greedy_genome
from .multi import run_nsga2


def validate_search_parameters(algorithm,*,seed=42,budget=1000,population=40,mutation_rate=0.15,weight=0.5,fixed_alpha=None):
    if algorithm not in {"baseline","greedy","sa","ga","nsga2"}:
        raise ValidationError("未知算法")
    for value,label,low,high in ((seed,"种子",0,2**32-1),(budget,"预算",1,100000),(population,"种群",2,200)):
        if type(value) is not int or not low<=value<=high:
            raise ValidationError(f"{label} 必须是 {low}～{high} 的整数")
    for value,label in ((mutation_rate,"变异率"),(weight,"目标权重")):
        number(value,label)
        if not 0<=value<=1:
            raise ValidationError(f"{label} 必须在 0～1 之间")
    if fixed_alpha is not None and (type(fixed_alpha) is not int or not 0<=fixed_alpha<5):
        raise ValidationError("固定路由参数索引不合法")


def optimize(scenario,algorithm="nsga2",*,seed=42,budget=1000,population=40,mutation_rate=0.15,weight=0.5,fixed_alpha=None):
    validate_search_parameters(algorithm,seed=seed,budget=budget,population=population,mutation_rate=mutation_rate,weight=weight,fixed_alpha=fixed_alpha)
    ctx = Context(scenario,algorithm,seed,budget,population,mutation_rate,weight,fixed_alpha)
    if algorithm == "baseline" or not ctx.remaining:
        return ctx.finish("baseline" if algorithm == "baseline" else "budget")
    if not ctx.evaluator.demands:
        return ctx.finish("zero_demand")
    if algorithm == "greedy":
        genome = greedy_genome(ctx)
        ctx.call(Genome(genome.order,fixed_alpha or 0))
        return ctx.finish("deterministic")
    {"sa":run_sa,"ga":run_ga,"nsga2":run_nsga2}[algorithm](ctx)
    return ctx.finish()
