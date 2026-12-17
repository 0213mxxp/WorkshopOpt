from math import exp
from ..domain import Genome
from .common import repair


def greedy_genome(ctx):
    s = ctx.scenario
    n = len(s.machines)
    volume = {m.id:0.0 for m in s.machines}
    flow = {}
    for f in s.flows:
        volume[f.source] += f.demand
        volume[f.target] += f.demand
        flow[(f.source,f.target)] = flow.get((f.source,f.target),0)+f.demand
    machines = sorted(range(n),key=lambda m:(-volume[s.machines[m].id],m))
    r = ctx.evaluator.router
    zero = [0.0]*len(s.edges)
    distances = [[r.path(a,b,zero,0,0)[2] for b in r.slot_nodes] for a in r.slot_nodes]
    placed = {}
    order = [-1]*n
    for m in machines:
        available = [k for k in range(n) if order[k] == -1 and s.fits(m,k)]
        if not available:
            return Genome(repair(s,tuple(machines)),0)
        mid = s.machines[m].id
        def cost(k):
            if not placed:
                return (sum(distances[k]),k)
            return (sum((flow.get((mid,s.machines[p].id),0)+flow.get((s.machines[p].id,mid),0))*distances[k][location] for p,location in placed.items()),sum(distances[k]),k)
        location = min(available,key=cost)
        placed[m] = location
        order[location] = m
    return Genome(tuple(order),0)


def run_sa(ctx):
    current = ctx.baseline
    while ctx.remaining:
        ev = ctx.call(ctx.mutate(current.genome,force=True))
        progress = len(ctx.history)/ctx.budget
        temperature = 0.2*(0.002/0.2)**progress
        delta = ctx.score(ev)-ctx.score(current)
        if delta <= 0 or ctx.rng.random() < exp(-delta/temperature):
            current = ev


def run_ga(ctx):
    population = [ctx.baseline]
    while ctx.remaining and len(population)<ctx.population:
        population.append(ctx.call(ctx.random_genome()))
    while ctx.remaining:
        elite = min(population,key=ctx.score)
        next_pop = [elite]
        def tournament():
            i,j = ctx.rng.integers(len(population),size=2)
            return min((population[int(i)],population[int(j)]),key=ctx.score)
        while ctx.remaining and len(next_pop)<ctx.population:
            next_pop.append(ctx.call(ctx.child(tournament().genome,tournament().genome)))
        population = next_pop
