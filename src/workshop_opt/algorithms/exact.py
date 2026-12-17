from itertools import permutations
from ..domain import Genome, ValidationError, ALPHAS
from ..evaluation import Evaluator
from .common import dominates


def enumerate_reference(scenario):
    if len(scenario.machines)>7:
        raise ValidationError("精确枚举仅支持最多 7 台设备")
    evaluator = Evaluator(scenario,cache_size=0)
    archive = []
    for order in permutations(range(len(scenario.machines))):
        if any(not scenario.fits(m,k) for k,m in enumerate(order)):
            continue
        for alpha in range(len(ALPHAS)):
            ev = evaluator.evaluate(Genome(order,alpha))
            if not any(dominates(a.objectives,ev.objectives) or a.objectives == ev.objectives for a in archive):
                archive = [a for a in archive if not dominates(ev.objectives,a.objectives)] + [ev]
    return sorted(archive,key=lambda e:e.objectives)
