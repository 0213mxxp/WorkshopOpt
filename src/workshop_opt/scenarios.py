"""Deterministic synthetic scenarios, not measured factory records."""
from math import ceil
import numpy as np
from .domain import Scenario, Machine, Slot, Node, Edge, Flow, ValidationError


def generate_scenario(n=12,bottleneck=False,seed=42):
    if type(n) is not int or n not in (1,6,12,20):
        raise ValidationError("内置规模支持整数 1、6、12、20")
    if type(seed) is not int or not 0<=seed<=2**32-1:
        raise ValidationError("生成种子必须是 0～2^32-1 的整数")
    rng = np.random.default_rng(seed)
    cols = {1:1,6:3,12:4,20:5}[n]
    rows = ceil(n/cols)
    nodes,edges,slots = [],[],[]
    for r in range(rows+1):
        for c in range(cols*2+1):
            nodes.append(Node(f"J{r}_{c}",float(c*5),float(r*10)))
    for r in range(rows+1):
        for c in range(cols*2):
            # Central cross-aisle is deliberately scarce in bottleneck cases.
            cap = 18.0 if bottleneck and c//2 == cols//2 else 100.0
            edges.append(Edge(f"H{r}_{c}",f"J{r}_{c}",f"J{r}_{c+1}",cap))
    for r in range(rows):
        for c in range(0,cols*2+1,2):
            cap = 14.0 if bottleneck and c == 2*(cols//2) else 80.0
            edges.append(Edge(f"V{r}_{c}",f"J{r}_{c}",f"J{r+1}_{c}",cap))
    for i in range(n):
        r,c = divmod(i,cols)
        node = f"P{i+1:02d}"
        nodes.append(Node(node,float(c*10+5),float(r*10+2)))
        edges.append(Edge(f"A{i+1:02d}",f"J{r}_{2*c+1}",node,100.0))
        slots.append(Slot(f"S{i+1:02d}",float(c*10+2),float(r*10+2),6.0,6.0,node))
    machines = tuple(Machine(f"M{i+1:02d}",f"设备 {i+1:02d}",float(rng.integers(3,6)),float(rng.integers(3,6))) for i in range(n))
    pairs = {}
    for i in range(n):
        if n == 1:
            break
        # Ring process chain plus a few cross-process transfers.
        pairs[(i,(i+1)%n)] = float(rng.integers(8,25))
        j = int(rng.integers(n))
        if i != j:
            pairs[(i,j)] = pairs.get((i,j),0.0)+float(rng.integers(2,12))
    flows = tuple(Flow(machines[i].id,machines[j].id,q) for (i,j),q in sorted(pairs.items()))
    initial = tuple(machines[int(i)].id for i in rng.permutation(n))
    return Scenario(id=f"synthetic-{n}-{'bottleneck' if bottleneck else 'normal'}",width=float(cols*10),height=float(rows*10),machines=machines,slots=tuple(slots),nodes=tuple(nodes),edges=tuple(edges),flows=flows,initial_assignment=initial,data_source="synthetic",generator_seed=seed)
