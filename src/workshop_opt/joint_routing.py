"""Bounded feasibility search for small, integral, fixed-layout networks."""
from dataclasses import asdict, dataclass, replace

from .domain import Genome, Scenario, ValidationError
from .evaluation import Evaluation, Route
from .io import scenario_hash
from .reroute import _Repair

MAX_STEPS = 150_000


@dataclass(frozen=True)
class JointResult:
    status: str
    reason: str
    budget: int
    path_steps: int
    trials: int
    path_counts: tuple[int, ...]
    solution: Evaluation | None


class _Limit(Exception):
    pass


def joint_routing(scenario: Scenario, genome: Genome, *, budget=MAX_STEPS) -> JointResult:
    """Find a witness or exhaust all simple paths. Never round fractional inputs."""
    if type(budget) is not int or not 1 <= budget <= MAX_STEPS:
        raise ValidationError(f'联合搜索预算须为 1～{MAX_STEPS} 的整数')
    repair = _Repair(scenario)
    tasks = repair.evaluator.evaluate(genome).routes
    router = repair.router
    path_steps = trials = 0
    counts = []

    def result(status, reason, solution=None):
        return JointResult(status, reason, budget, path_steps, trials, tuple(counts), solution)

    if len(scenario.nodes) > 32 or len(scenario.edges) > 64 or len(tasks) > 16:
        return result('undetermined', 'size_limit')
    if any(not q.is_integer() for q in router.capacities) or any(not r.demand.is_integer() for r in tasks):
        return result('undetermined', 'non_integral')

    def paths(node, target, demand, nodes, edges):
        nonlocal path_steps
        if path_steps + trials >= budget:
            raise _Limit
        path_steps += 1
        if node == target:
            yield nodes, edges
            return
        for nxt, edge, _ in router.adj[node]:
            if nxt not in nodes and router.capacities[edge] >= demand:
                yield from paths(nxt, target, demand, nodes + (nxt,), edges + (edge,))

    remaining = router.capacities.copy()
    selected = [None] * len(tasks)

    def assign(domains):
        nonlocal trials
        if not domains:
            return True
        # Fail early on the task with the fewest currently feasible paths.
        i = min(domains, key=lambda j: (len(domains[j]), -tasks[j].demand, j))
        # If every remaining task could use an edge together, its use cannot
        # affect feasibility. A subset of the other edges dominates a superset.
        total = sum(tasks[j].demand for j in domains)
        seen = []
        for nodes, edges in domains[i]:
            if path_steps + trials >= budget:
                raise _Limit
            trials += 1
            footprint = frozenset(k for k in edges if remaining[k] < total)
            if any(prev <= footprint for prev in seen):
                continue
            seen.append(footprint)
            for edge in edges:
                remaining[edge] -= tasks[i].demand
            reduced = {}
            for j, choices in domains.items():
                if j == i:
                    continue
                viable = [c for c in choices if all(remaining[k] >= tasks[j].demand for k in c[1])]
                if not viable:
                    break
                reduced[j] = viable
            else:
                selected[i] = (nodes, edges)
                if assign(reduced):
                    return True
            for edge in edges:
                remaining[edge] += tasks[i].demand
        return False

    try:
        domains = {}
        for i, task in enumerate(tasks):
            start, end = (router.index[task.nodes[k]] for k in (0, -1))
            choices = []
            for option in paths(start, end, task.demand, (start,), ()):
                if len(choices) == 512:
                    return result('undetermined', 'path_limit')
                choices.append(option)
            counts.append(len(choices))
            if not choices:
                return result('proven_infeasible', 'no_path')
            domains[i] = sorted(choices, key=lambda c: sum(router.lengths[k] for k in c[1]))
        # Tighten the slack test using edges that each task could actually use.
        possible = [0] * len(remaining)
        for i, choices in domains.items():
            for k in {k for _, edges in choices for k in edges}:
                possible[k] += tasks[i].demand
        for k, maximum in enumerate(possible):
            if maximum <= remaining[k]:
                remaining[k] = float('inf')
        if not assign(domains):
            return result('proven_infeasible', 'exhausted')
    except _Limit:
        return result('undetermined', 'budget_exhausted')

    routes = tuple(Route(task.source, task.target, task.demand,
                         tuple(router.nodes[k].id for k in nodes),
                         tuple(repair.edge_ids[k] for k in edges),
                         sum(router.lengths[k] for k in edges))
                   for task, (nodes, edges) in zip(tasks, selected))
    solution = repair.evaluate(genome, routes)
    if solution.overloaded_edges:
        raise ValidationError('联合搜索结果超出容量')
    return result('capacity_met', 'witness', solution)


def expanded(scenario, increment):
    return replace(scenario, edges=tuple(replace(e, capacity=e.capacity + increment)
                                         for e in scenario.edges))


def capacity_threshold(scenario, genome, *, limit=16, budget=MAX_STEPS):
    """Binary search with two independently replayable endpoints. Stop on unknown."""
    if type(limit) is not int or not 0 <= limit <= 64:
        raise ValidationError('统一扩容上限须为 0～64 的整数')
    probes = []
    low, high = -1, None
    witness = None
    step = 0
    while True:
        if any(edge.capacity + step > 1e9 for edge in scenario.edges):
            reason = 'capacity_limit'
            break
        check = joint_routing(expanded(scenario, step), genome, budget=budget)
        probes.append(dict(increment=step, status=check.status, reason=check.reason,
                           path_steps=check.path_steps, trials=check.trials, path_counts=check.path_counts))
        if check.status == 'undetermined':
            reason = check.reason
            break
        if check.solution is None:
            low = step
        else:
            high, witness = step, check.solution
        if high == low + 1:
            reason = 'minimum'
            break
        if low == limit:
            reason = 'above_limit'
            break
        step = limit if high is None else (low + high) // 2
    return dict(input_sha256=scenario_hash(scenario), genome=asdict(genome),
                limit=limit, budget_per_probe=budget, reason=reason, probes=probes,
                infeasible_through=None if low < 0 else low, feasible_at=high,
                minimum=high if reason == 'minimum' else None,
                solution=asdict(witness) if witness else None)
