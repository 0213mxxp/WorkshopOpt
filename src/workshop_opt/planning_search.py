"""Constrained candidate generation with the unchanged objective evaluator."""
from .algorithms.common import Context
from .algorithms.search import validate_search_parameters
from .algorithms.single import run_sa,run_ga,greedy_genome
from .algorithms.multi import run_nsga2
from .domain import Genome


class PlanningContext(Context):
    def __init__(self,problem,*args):
        self.constraints=problem.constraints
        super().__init__(problem.scenario,*args)

    def call(self,genome):
        self.constraints.validate_order(genome.order)
        return super().call(genome)

    def random_genome(self):
        if self.constraints.unrestricted:
            return super().random_genome()
        order=list(self.constraints.reference)
        free=self.constraints.free_slots
        maximum=min(len(free),self.constraints.max_moves)
        if maximum>=2:
            count=int(self.rng.integers(2,maximum+1))
            positions=self.rng.choice(free,count,replace=False)
            values=self.rng.permutation([order[k] for k in positions])
            for k,m in zip(positions,values):
                order[int(k)]=int(m)
        return Genome(self.constraints.project(tuple(order)),self.alpha())

    def mutate(self,genome,force=False):
        if self.constraints.unrestricted:
            return super().mutate(genome,force)
        order=list(genome.order)
        alpha=genome.alpha_index
        free=self.constraints.free_slots
        if force or self.rng.random()<self.mutation_rate:
            if len(free)>=2 and self.constraints.max_moves>=2 and (self.fixed_alpha is not None or self.rng.random()<.8):
                i,j=self.rng.choice(free,2,replace=False)
                order[i],order[j]=order[j],order[i]
            else:
                alpha=self.alpha()
        if self.fixed_alpha is not None:
            alpha=self.fixed_alpha
        return Genome(self.constraints.project(tuple(order)),alpha)


def optimize_plan(problem,algorithm='nsga2',*,seed=42,budget=500,population=40,mutation_rate=.15,weight=.5,fixed_alpha=None):
    validate_search_parameters(algorithm,seed=seed,budget=budget,population=population,mutation_rate=mutation_rate,weight=weight,fixed_alpha=fixed_alpha)
    ctx=PlanningContext(problem,algorithm,seed,budget,population,mutation_rate,weight,fixed_alpha)
    if algorithm=='baseline' or not ctx.remaining:
        return ctx.finish('baseline' if algorithm=='baseline' else 'budget')
    if not ctx.evaluator.demands:
        return ctx.finish('zero_demand')
    if algorithm=='greedy':
        genome=greedy_genome(ctx)
        ctx.call(Genome(ctx.constraints.project(genome.order),fixed_alpha or 0))
        return ctx.finish('deterministic')
    {'sa':run_sa,'ga':run_ga,'nsga2':run_nsga2}[algorithm](ctx)
    return ctx.finish()
