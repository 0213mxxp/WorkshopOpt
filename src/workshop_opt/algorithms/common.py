"""Permutation feasibility, non-dominated sorting and search bookkeeping."""
from dataclasses import dataclass, asdict
from time import perf_counter
import numpy as np
from ..domain import Genome, ValidationError
from ..evaluation import Evaluator, Evaluation


def dominates(a,b):
    return a[0] <= b[0] and a[1] <= b[1] and (a[0] < b[0] or a[1] < b[1])


def nondominated(evaluations):
    unique = {}
    for ev in evaluations:
        unique.setdefault(ev.objectives,ev)
    points = list(unique.values())
    return sorted((ev for ev in points if not any(dominates(other.objectives,ev.objectives) for other in points)),key=lambda ev:ev.objectives)


def hypervolume_2d(points,reference):
    rx,ry = reference
    volume,height = 0.0,ry
    for x,y in sorted(set(tuple(p) for p in points)):
        if x > rx or y > ry:
            continue
        if y < height:
            volume += (rx-x)*(height-y)
            height = y
    return volume


def repair(scenario,order):
    """Preferred-order bipartite matching; guaranteed finite augmenting search."""
    n = len(scenario.machines)
    if any(type(m) is not int for m in order) or set(order) != set(range(n)) or len(order) != n:
        raise ValidationError("无法修复非设备排列")
    if all(scenario.fits(m,k) for k,m in enumerate(order)):
        return tuple(order)
    owner = {}
    choices = [sorted(range(n),key=lambda m:(m!=order[k],m)) for k in range(n)]
    def assign(slot,seen):
        for m in choices[slot]:
            if m in seen or not scenario.fits(m,slot):
                continue
            seen.add(m)
            if m not in owner or assign(owner[m],seen):
                owner[m] = slot
                return True
        return False
    for slot in sorted(range(n),key=lambda k:sum(scenario.fits(m,k) for m in range(n))):
        if not assign(slot,set()):
            raise ValidationError("设备尺寸不存在可行工位分配")
    result = [0]*n
    for machine,slot in owner.items():
        result[slot] = machine
    return tuple(result)


@dataclass
class SearchResult:
    algorithm: str
    seed: int
    budget: int
    evaluations: int
    elapsed_s: float
    config: dict
    baseline: Evaluation
    best: Evaluation
    pareto: tuple[Evaluation,...]
    history: tuple[dict,...]
    best_score: float
    baseline_score: float
    scales: tuple[float,float]
    stop_reason: str

    def as_dict(self):
        return asdict(self)


class Context:
    def __init__(self,scenario,algorithm,seed,budget,population,mutation_rate,weight,fixed_alpha):
        self.started = perf_counter()
        self.scenario = scenario
        self.algorithm,self.seed,self.budget = algorithm,seed,budget
        self.rng = np.random.default_rng(seed)
        self.population,self.mutation_rate,self.weight = population,mutation_rate,weight
        self.fixed_alpha = fixed_alpha
        self.evaluator = Evaluator(scenario)
        self.baseline = self.evaluator.evaluate(scenario.initial_genome())
        self.scales = (self.baseline.distance or 1.0,self.baseline.pressure or 1.0)
        self.best = self.baseline
        self.archive = []
        self.history = []
        self.call(self.baseline.genome)

    def score(self,ev):
        return self.weight*ev.distance/self.scales[0]+(1-self.weight)*ev.pressure/self.scales[1]

    @property
    def remaining(self):
        return self.budget-len(self.history)

    def call(self,genome):
        if not self.remaining:
            raise RuntimeError("Evaluation budget exhausted")
        ev = self.evaluator.evaluate(genome)
        candidate_score,best_score = self.score(ev),self.score(self.best)
        if candidate_score < best_score or candidate_score == best_score and dominates(ev.objectives,self.best.objectives):
            self.best = ev
        if not any(dominates(a.objectives,ev.objectives) or a.objectives == ev.objectives for a in self.archive):
            self.archive = [a for a in self.archive if not dominates(ev.objectives,a.objectives)] + [ev]
        self.history.append(dict(evaluation=len(self.history)+1,distance=ev.distance,pressure=ev.pressure,best_score=self.score(self.best),alpha_index=genome.alpha_index,order=list(genome.order)))
        return ev

    def alpha(self):
        return self.fixed_alpha if self.fixed_alpha is not None else int(self.rng.integers(5))

    def random_genome(self):
        order = tuple(int(m) for m in self.rng.permutation(len(self.scenario.machines)))
        return Genome(repair(self.scenario,order),self.alpha())

    def mutate(self,genome,force=False):
        order = list(genome.order)
        alpha = genome.alpha_index
        if force or self.rng.random() < self.mutation_rate:
            if len(order)>1 and (self.fixed_alpha is not None or self.rng.random()<0.8):
                i,j = self.rng.choice(len(order),2,replace=False)
                order[i],order[j] = order[j],order[i]
            else:
                alpha = self.alpha()
        if self.fixed_alpha is not None:
            alpha = self.fixed_alpha
        return Genome(repair(self.scenario,tuple(order)),alpha)

    def child(self,a,b):
        n = len(a.order)
        if n < 2:
            return self.mutate(a)
        left,right = sorted(int(x) for x in self.rng.choice(n+1,2,replace=False))
        child = [-1]*n
        child[left:right] = a.order[left:right]
        unused = [m for m in b.order if m not in child]
        for k in list(range(right,n))+list(range(left)):
            child[k] = unused.pop(0)
        alpha = a.alpha_index if self.rng.random()<0.5 else b.alpha_index
        return self.mutate(Genome(repair(self.scenario,tuple(child)),alpha))

    def finish(self,reason="budget"):
        return SearchResult(self.algorithm,self.seed,self.budget,len(self.history),perf_counter()-self.started,dict(population=self.population,mutation_rate=self.mutation_rate,weight=self.weight,fixed_alpha=self.fixed_alpha),self.baseline,self.best,tuple(sorted(self.archive,key=lambda e:e.objectives)),tuple(self.history),self.score(self.best),self.score(self.baseline),self.scales,reason)
