"""Immutable scenario edits and hard relocation constraints."""
from dataclasses import dataclass,replace
from .domain import Flow,Genome,ValidationError,number


def _require(condition,message):
    if not condition:
        raise ValidationError(message)


@dataclass(frozen=True)
class RelocationConstraints:
    scenario: object
    reference: tuple[int,...]
    locked: tuple[int,...]
    max_moves: int

    @property
    def unrestricted(self):
        return not self.locked and self.max_moves>=len(self.reference)

    @property
    def free_slots(self):
        return tuple(k for k,m in enumerate(self.reference) if m not in self.locked)

    def moved(self,order):
        return sum(a!=b for a,b in zip(order,self.reference))

    def validate_order(self,order):
        n=len(self.reference)
        _require(type(order) is tuple and len(order)==n and all(type(m) is int for m in order) and set(order)==set(range(n)),"布局必须是完整整数排列")
        _require(all(self.scenario.fits(m,k) for k,m in enumerate(order)),"布局违反设备尺寸约束")
        _require(all(order[k]==m for k,m in enumerate(self.reference) if m in self.locked),"布局移动了锁定设备")
        _require(self.moved(order)<=self.max_moves,"布局超过最多搬迁台数")

    def project(self,order):
        n=len(self.reference)
        _require(type(order) is tuple and len(order)==n and all(type(m) is int for m in order) and set(order)==set(range(n)),"无法修复非设备排列")
        positions={m:k for k,m in enumerate(self.reference)}
        result=list(self.reference)
        seen=set()
        accepted=0
        for start in range(n):
            if start in seen or order[start]==self.reference[start]:
                continue
            cycle=[]
            slot=start
            while slot not in seen:
                seen.add(slot)
                cycle.append(slot)
                slot=positions[order[slot]]
            if accepted+len(cycle)>self.max_moves:
                continue
            if any(self.reference[k] in self.locked or not self.scenario.fits(order[k],k) for k in cycle):
                continue
            for k in cycle:
                result[k]=order[k]
            accepted+=len(cycle)
        result=tuple(result)
        self.validate_order(result)
        return result


@dataclass(frozen=True)
class PlanningProblem:
    source: object
    scenario: object
    request: dict
    constraints: RelocationConstraints
    reference_genome: Genome


def _rows(request,key,fields):
    rows=request.get(key,[])
    _require(type(rows) is list and len(rows)<=1600,f"{key} 必须为有限长度列表")
    for row in rows:
        _require(type(row) is dict and set(row)==set(fields),f"{key} 条目字段不完整或含未知字段")
    return rows


def _ids(request,key,known):
    values=request.get(key,[])
    _require(type(values) is list and all(type(v) is str for v in values),f"{key} 必须为 id 列表")
    _require(len(set(values))==len(values),f"{key} 不允许重复 id")
    _require(set(values)<=known,f"{key} 包含未知 id")
    return tuple(sorted(values))


def _check_connectivity(source,edges,flows,assignment):
    if not any(f.demand>0 for f in flows):
        return
    adjacent={n.id:[] for n in source.nodes}
    for e in edges:
        adjacent[e.source].append(e.target)
        adjacent[e.target].append(e.source)
    component={}
    for node in adjacent:
        if node in component:
            continue
        label=len(component)
        pending=[node]
        component[node]=label
        while pending:
            for other in adjacent[pending.pop()]:
                if other not in component:
                    component[other]=label
                    pending.append(other)
    first=component[source.slots[0].access_node]
    isolated=[s.id for s in source.slots if component[s.access_node]!=first]
    if isolated:
        locations={m:component[s.access_node] for s,m in zip(source.slots,assignment)}
        affected=[f.source+'→'+f.target for f in flows if f.demand>0 and locations[f.source]!=locations[f.target]]
        groups={}
        for s in source.slots:
            groups.setdefault(component[s.access_node],[]).append(s.id)
        detail=" / ".join("["+", ".join(slots)+"]" for slots in groups.values())
        raise ValidationError("通道变更造成断连；工位连通分组："+detail+"；参考分配中无法运输的任务："+(', '.join(affected) or '无，但本版要求全部候选工位连通'))


def prepare_plan(source,request):
    allowed={'flows','capacities','closed_edges','locked_machines','max_moves','reference_order','reference_alpha'}
    _require(type(request) is dict and not set(request)-allowed,"变更请求必须为对象且不能含未知字段")
    mids={m.id for m in source.machines}
    eids={e.id for e in source.edges}
    reference=request.get('reference_order',list(source.initial_assignment))
    _require(type(reference) is list and len(reference)==len(mids) and all(type(m) is str for m in reference) and set(reference)==mids,"reference_order 必须是完整设备 id 排列")
    indices={m.id:i for i,m in enumerate(source.machines)}
    ref_order=tuple(indices[m] for m in reference)
    _require(all(source.fits(m,k) for k,m in enumerate(ref_order)),"参考分配违反设备尺寸约束")
    alpha=request.get('reference_alpha',0)
    _require(type(alpha) is int and 0<=alpha<5,"参考路由参数索引必须为 0～4 的整数")
    limit=request.get('max_moves')
    _require(limit is None or type(limit) is int and 0<=limit<=len(mids),"max_moves 必须为 0～设备数的整数或 null")
    locked=_ids(request,'locked_machines',mids)
    closed=_ids(request,'closed_edges',eids)
    flows={(f.source,f.target):f.demand for f in source.flows}
    flow_edits={}
    for row in _rows(request,'flows',('source','target','demand')):
        a,b,q=row['source'],row['target'],row['demand']
        _require(type(a) is str and type(b) is str and a in mids and b in mids,"物流变更引用未知设备")
        _require((a,b) not in flow_edits,"同一物流需求不允许重复覆盖")
        number(q,'物流需求',nonnegative=True)
        _require(a!=b or q==0,"设备自身的需求必须为零")
        flow_edits[(a,b)]=float(q)
    flows.update(flow_edits)
    capacities={}
    for row in _rows(request,'capacities',('edge_id','capacity')):
        eid,c=row['edge_id'],row['capacity']
        _require(type(eid) is str and eid in eids,"容量变更引用未知通道")
        _require(eid not in capacities and eid not in closed,"同一通道不允许重复修改或同时关闭和修改容量")
        number(c,'通道容量',positive=True)
        capacities[eid]=float(c)
    new_edges=tuple(replace(e,capacity=capacities.get(e.id,e.capacity)) for e in source.edges if e.id not in closed)
    new_flows=tuple(Flow(a,b,float(q)) for (a,b),q in sorted(flows.items()))
    _check_connectivity(source,new_edges,new_flows,reference)
    scenario=replace(source,edges=new_edges,flows=new_flows,initial_assignment=tuple(reference))
    normalized=dict(flows=[dict(source=a,target=b,demand=q) for (a,b),q in sorted(flow_edits.items())],capacities=[dict(edge_id=e,capacity=c) for e,c in sorted(capacities.items())],closed_edges=list(closed),locked_machines=list(locked),max_moves=limit,reference_order=list(reference),reference_alpha=alpha)
    constraints=RelocationConstraints(scenario,ref_order,tuple(sorted(indices[m] for m in locked)),len(mids) if limit is None else limit)
    constraints.validate_order(ref_order)
    return PlanningProblem(source,scenario,normalized,constraints,Genome(ref_order,alpha))


def move_rows(problem,order):
    problem.constraints.validate_order(order)
    before={m:k for k,m in enumerate(problem.constraints.reference)}
    after={m:k for k,m in enumerate(order)}
    return [dict(machine_id=m.id,from_slot=problem.scenario.slots[before[i]].id,to_slot=problem.scenario.slots[after[i]].id) for i,m in enumerate(problem.scenario.machines) if before[i]!=after[i]]
