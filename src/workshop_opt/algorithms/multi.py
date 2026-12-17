"""NSGA-II: non-dominated ranks, crowding and elitist environmental selection."""
from .common import dominates


def ranks_and_crowding(population):
    size = len(population)
    dominated = [[] for _ in population]
    counts = [0]*size
    for i in range(size):
        for j in range(i+1,size):
            if dominates(population[i].objectives,population[j].objectives):
                dominated[i].append(j)
                counts[j] += 1
            elif dominates(population[j].objectives,population[i].objectives):
                dominated[j].append(i)
                counts[i] += 1
    front = [i for i in range(size) if counts[i] == 0]
    fronts,ranks,crowding = [],[0]*size,[0.0]*size
    rank = 0
    while front:
        fronts.append(front)
        for i in front:
            ranks[i] = rank
        for axis in (0,1):
            ordered = sorted(front,key=lambda i:(population[i].objectives[axis],i))
            low,high = population[ordered[0]].objectives[axis],population[ordered[-1]].objectives[axis]
            if high == low:
                continue
            crowding[ordered[0]] = crowding[ordered[-1]] = float("inf")
            for k in range(1,len(ordered)-1):
                crowding[ordered[k]] += (population[ordered[k+1]].objectives[axis]-population[ordered[k-1]].objectives[axis])/(high-low)
        following = []
        for i in front:
            for j in dominated[i]:
                counts[j] -= 1
                if counts[j] == 0:
                    following.append(j)
        front = following
        rank += 1
    return fronts,ranks,crowding


def run_nsga2(ctx):
    population = [ctx.baseline]
    while ctx.remaining and len(population)<ctx.population:
        population.append(ctx.call(ctx.random_genome()))
    while ctx.remaining:
        _,ranks,crowding = ranks_and_crowding(population)
        def tournament():
            i,j = (int(k) for k in ctx.rng.integers(len(population),size=2))
            return population[min((i,j),key=lambda k:(ranks[k],-crowding[k],k))]
        offspring = []
        while ctx.remaining and len(offspring)<ctx.population:
            offspring.append(ctx.call(ctx.child(tournament().genome,tournament().genome)))
        combined = population+offspring
        fronts,_,crowding = ranks_and_crowding(combined)
        chosen = []
        for front in fronts:
            if len(chosen)+len(front)<=ctx.population:
                chosen.extend(front)
            else:
                chosen.extend(sorted(front,key=lambda k:(-crowding[k],k))[:ctx.population-len(chosen)])
                break
        population = [combined[k] for k in chosen]
