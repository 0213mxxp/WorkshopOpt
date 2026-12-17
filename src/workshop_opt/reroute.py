"""Deterministic, bounded route repair with the machine assignment held fixed."""
from dataclasses import dataclass
from heapq import heappop, heappush

from .capacity_bounds import CapacityBound, OVERLOAD_LIMIT, capacity_bound
from .domain import ValidationError
from .evaluation import Evaluation, Evaluator, Route

MAX_BUDGET = 500


@dataclass(frozen=True)
class RerouteResult:
    baseline: Evaluation
    best: Evaluation
    budget: int
    attempts: int
    accepted: int
    status: str
    bound: CapacityBound

    @property
    def feasibility(self):
        if not self.best.overloaded_edges:
            return 'capacity_met'
        return 'proven_infeasible' if self.bound.disproves_feasibility else 'undetermined'

    @property
    def changed_routes(self):
        return tuple((old, new) for old, new in zip(self.baseline.routes, self.best.routes)
                     if old.edges != new.edges)


def _score(ev):
    return (bool(ev.overloaded_edges), ev.excess_tasks, ev.max_utilization,
            ev.overloaded_edges, ev.distance, ev.pressure)


class _Repair:
    def __init__(self, scenario):
        self.evaluator = Evaluator(scenario, cache_size=0)
        self.router = self.evaluator.router
        self.edge_ids = tuple(edge.id for edge in scenario.edges)
        self.edge_index = {eid: i for i, eid in enumerate(self.edge_ids)}

    def _loads(self, routes, omitted=None):
        # Rebuild rather than subtracting a possibly much larger task from a
        # rounded sum, which could erase small demands on a nearly full edge.
        loads = [0.0] * len(self.edge_ids)
        for i, route in enumerate(routes):
            if i != omitted:
                for edge in route.edges:
                    loads[self.edge_index[edge]] += route.demand
        return loads

    def evaluate(self, genome, routes):
        loads = self._loads(routes)
        ratios = [load / cap for load, cap in zip(loads, self.router.capacities)]
        return Evaluation(
            genome=genome, distance=sum(r.demand * r.distance for r in routes),
            pressure=sum(u * u for u in ratios), edge_loads=tuple(loads),
            max_utilization=max(ratios, default=0.0),
            overloaded_edges=sum(u > OVERLOAD_LIMIT for u in ratios),
            excess_tasks=sum(max(0.0, load - cap) for load, cap in zip(loads, self.router.capacities)),
            routes=routes,
        )

    def alternate(self, route, background, strict):
        router = self.router
        start, end = (router.index[route.nodes[i]] for i in (0, -1))
        costs = []
        for load, cap in zip(background, router.capacities):
            new = load + route.demand
            # Difference of the excess before and after addition, expressed
            # this way to avoid cancellation when the edge is already over.
            costs.append(None if strict and new / cap > OVERLOAD_LIMIT else
                         (0.0 if strict else min(route.demand, max(0.0, new - cap))))
        best = {start: (0.0, 0.0)}
        prev = {}
        heap = [(0.0, 0.0, start)]
        while heap:
            excess, length, node = heappop(heap)
            if (excess, length) != best[node]:
                continue
            if node == end:
                break
            for neighbor, edge, meters in router.adj[node]:
                cost = costs[edge]
                if cost is None:
                    continue
                value = (excess + cost, length + meters)
                if neighbor not in best or value < best[neighbor]:
                    best[neighbor] = value
                    prev[neighbor] = (node, edge)
                    heappush(heap, (*value, neighbor))
        if end not in best:
            return None
        nodes, edges = [end], []
        while nodes[-1] != start:
            node, edge = prev[nodes[-1]]
            nodes.append(node)
            edges.append(edge)
        return Route(route.source, route.target, route.demand,
                     tuple(router.nodes[i].id for i in reversed(nodes)),
                     tuple(self.edge_ids[i] for i in reversed(edges)),
                     sum(router.lengths[i] for i in edges))


def reroute(scenario, genome, *, budget=100):
    """Try bounded whole-task reroutes; never infer infeasibility from failure."""
    if type(budget) is not int or not 1 <= budget <= MAX_BUDGET:
        raise ValidationError(f'重路由预算必须为 1～{MAX_BUDGET} 的整数')
    repair = _Repair(scenario)
    baseline = current = repair.evaluator.evaluate(genome)
    attempts = accepted = 0
    while current.overloaded_edges and attempts < budget:
        overloaded = {edge for edge, load, cap in zip(repair.edge_ids, current.edge_loads,
                                                       repair.router.capacities)
                      if load / cap > OVERLOAD_LIMIT}
        best = current
        for i, route in enumerate(current.routes):
            if overloaded.isdisjoint(route.edges):
                continue
            background = repair._loads(current.routes, omitted=i)
            for strict in (True, False):
                if attempts == budget:
                    break
                attempts += 1
                alternate = repair.alternate(route, background, strict)
                if alternate is None or alternate.edges == route.edges:
                    continue
                routes = current.routes[:i] + (alternate,) + current.routes[i + 1:]
                candidate = repair.evaluate(genome, routes)
                if _score(candidate) < _score(best):
                    best = candidate
            if attempts == budget or not best.overloaded_edges:
                break
        if best is current:
            break
        current = best
        accepted += 1
    status = ('capacity_met' if not current.overloaded_edges else
              'budget_exhausted' if attempts == budget else 'no_local_improvement')
    return RerouteResult(baseline, current, budget, attempts, accepted, status,
                         capacity_bound(scenario, genome))
