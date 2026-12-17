"""Necessary capacity conditions for a fixed assignment with unsplit OD flows."""
from dataclasses import dataclass
from math import fsum

from .domain import Genome, Scenario

OVERLOAD_LIMIT = 1 + 1e-12


@dataclass(frozen=True)
class Cut:
    partition: str
    boundary: float | str
    edges: tuple[str, ...]
    demand: float
    capacity: float
    largest_task: float
    largest_edge: float
    excess_floor: float

    @property
    def peak_floor(self):
        return max(self.demand / self.capacity, self.largest_task / self.largest_edge)


@dataclass(frozen=True)
class CapacityBound:
    peak_floor: float
    excess_floor: float
    peak_witness: Cut | None
    disjoint_witnesses: tuple[Cut, ...]

    @property
    def disproves_feasibility(self):
        return self.peak_floor > OVERLOAD_LIMIT


def _partitions(scenario, occupied):
    for axis in ('x', 'y'):
        coords = {node.id: getattr(node, axis) for node in scenario.nodes}
        for value in sorted(set(coords.values()))[:-1]:
            yield axis, float(value), {k for k, v in coords.items() if v <= value}
    for node in sorted(occupied):
        yield 'node', node, {node}


def capacity_bound(scenario: Scenario, genome: Genome) -> CapacityBound:
    """Scan axis cuts and access nodes for an already validated assignment.

    Every separated demand must cross at least once. A whole task must fit
    through a single crossing edge. Distinct cuts may share edges, so sum
    excess floors only over a greedy edge-disjoint subfamily.
    """
    access = {scenario.machines[m].id: slot.access_node
              for m, slot in zip(genome.order, scenario.slots)}
    tasks = [(access[f.source], access[f.target], f.demand) for f in scenario.flows if f.demand]
    strongest = None
    candidates = []
    for axis, value, side in _partitions(scenario, set(access.values())):
        demands = [q for u, v, q in tasks if (u in side) != (v in side)]
        if not demands:
            continue
        edges = [e for e in scenario.edges if (e.source in side) != (e.target in side)]
        total = fsum(demands)
        capacity = fsum(e.capacity for e in edges)
        widest = float(max(e.capacity for e in edges))
        # Assign each task to its first crossing. If several oversized tasks
        # share an edge, charging each one its own widest capacity is conservative.
        unavoidable = max(total - capacity, fsum(max(0., q - widest) for q in demands))
        cut = Cut(axis, value, tuple(e.id for e in edges), total, capacity,
                  max(demands), widest, unavoidable)
        if strongest is None or cut.peak_floor > strongest.peak_floor:
            strongest = cut
        if unavoidable > 0:
            candidates.append(cut)
    used = set()
    selected = []
    for cut in sorted(candidates, key=lambda c: -c.excess_floor):
        if used.isdisjoint(cut.edges):
            used.update(cut.edges)
            selected.append(cut)
    return CapacityBound(strongest.peak_floor if strongest else 0.,
                         fsum(c.excess_floor for c in selected), strongest, tuple(selected))
