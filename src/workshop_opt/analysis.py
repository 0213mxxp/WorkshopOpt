"""Explain physical edge loads and project changes while holding routes fixed."""
from collections import Counter
from dataclasses import dataclass,asdict
from math import hypot,isfinite
from decimal import Decimal,localcontext
from .domain import Scenario,ValidationError
from .evaluation import Evaluation,Evaluator
from .io import canonical_json


@dataclass(frozen=True)
class Channel:
    edge_id: str
    source_node: str
    target_node: str
    length_m: float
    load: float
    capacity: float
    utilization: float
    excess: float
    pressure_fraction: float


@dataclass(frozen=True)
class Contribution:
    edge_id: str
    route_index: int
    source: str
    target: str
    tasks_per_hour: float
    crossings: int
    load: float
    share: float
    route_distance_m: float


@dataclass(frozen=True)
class Projection:
    demand_factor: float
    capacity_factor: float
    target_utilization: float
    distance: float
    pressure: float
    max_utilization: float
    overloaded_edges: int
    above_target_edges: int
    excess_tasks: float
    required_capacity_factor: float | None
    capacity_requirement_status: str
    maximum_demand_factor: float | None
    demand_ceiling_status: str
    edge_loads: tuple[float,...]
    edge_utilizations: tuple[float,...]

    def as_dict(self):
        return asdict(self)


def _factor(value,label,*,positive=False,maximum=None):
    if type(value) not in (int,float):
        raise ValidationError(f"{label} 必须为有限数值")
    try:
        value=float(value)
    except (OverflowError,ValueError) as exc:
        raise ValidationError(f"{label} 无法表示为有限浮点数") from exc
    if not isfinite(value) or value<0 or positive and value==0 or maximum is not None and value>maximum:
        raise ValidationError(f"{label} 必须为有限的{'正' if positive else '非负'}数值"+(f"且不超过 {maximum:g}" if maximum is not None else ""))
    return value


def _scaled(value,factor,label):
    result=value*factor
    if not isfinite(result) or value>0 and factor>0 and result==0:
        raise ValidationError(f"缩放后的{label}超出浮点数可表示范围，请调整倍率")
    return result


def _threshold(value):
    result=float(value)
    if not isfinite(result) or value>0 and result==0:
        return None,"beyond_float_range"
    return result,"finite"


class SolutionAnalysis:
    """A validated immutable-solution view; forecasts never reroute or optimize."""
    def __init__(self,scenario,evaluation):
        if not isinstance(scenario,Scenario) or not isinstance(evaluation,Evaluation):
            raise ValidationError("诊断需要有效的场景和评价结果")
        actual=Evaluator(scenario,cache_size=0).evaluate(evaluation.genome)
        if canonical_json(actual.as_dict())!=canonical_json(evaluation.as_dict()):
            raise ValidationError("诊断结果与当前场景不一致")
        self.scenario=scenario
        self.evaluation=evaluation
        nodes={node.id:node for node in scenario.nodes}
        channels=[]
        self._contributions={edge.id:[] for edge in scenario.edges}
        for k,edge in enumerate(scenario.edges):
            start,end=nodes[edge.source],nodes[edge.target]
            load=evaluation.edge_loads[k]
            utilization=load/edge.capacity
            channels.append(Channel(edge.id,edge.source,edge.target,hypot(start.x-end.x,start.y-end.y),load,edge.capacity,utilization,max(0.0,load-edge.capacity),utilization**2/evaluation.pressure if evaluation.pressure else 0.0))
        self.channels=tuple(sorted(channels,key=lambda row:(-row.utilization,row.edge_id)))
        by_id={channel.edge_id:channel for channel in channels}
        for k,route in enumerate(evaluation.routes):
            for edge_id,count in Counter(route.edges).items():
                load=route.demand*count
                total=by_id[edge_id].load
                self._contributions[edge_id].append(Contribution(edge_id,k,route.source,route.target,route.demand,count,load,load/total if total else 0.0,route.distance))
        for edge_id,rows in self._contributions.items():
            rows.sort(key=lambda row:(-row.load,row.source,row.target,row.route_index))
            if abs(sum(row.load for row in rows)-by_id[edge_id].load)>1e-9*max(1.0,by_id[edge_id].load):
                raise ValidationError("通道贡献任务量与共享负载不一致")

    def contributors(self,edge_id):
        if edge_id not in self._contributions:
            raise ValidationError("不存在所选物理通道")
        return tuple(self._contributions[edge_id])

    def project(self,*,demand_factor=1.0,capacity_factor=1.0,target_utilization=1.0):
        demand_factor=_factor(demand_factor,"需求倍率")
        capacity_factor=_factor(capacity_factor,"容量倍率",positive=True)
        target_utilization=_factor(target_utilization,"目标利用率",positive=True,maximum=1.0)
        reference=self.evaluation
        loads=tuple(_scaled(load,demand_factor,"通道负载") for load in reference.edge_loads)
        capacities=tuple(_scaled(edge.capacity,capacity_factor,"通道容量") for edge in self.scenario.edges)
        utilizations=tuple(load/cap for load,cap in zip(loads,capacities))
        if any(not isfinite(u) for u in utilizations):
            raise ValidationError("预测利用率超出浮点数可表示范围，请调整倍率")
        pressure=sum((u*u for u in utilizations),0.0)
        distance=sum((_scaled(route.demand,demand_factor,"任务量")*route.distance for route in reference.routes),0.0)
        excess=sum((max(0.0,load-cap) for load,cap in zip(loads,capacities)),0.0)
        if not all(isfinite(value) for value in (pressure,distance,excess)):
            raise ValidationError("预测目标超出浮点数可表示范围，请调整倍率")
        with localcontext() as context:
            context.prec=60
            ratios=[Decimal.from_float(float(load))/Decimal.from_float(float(edge.capacity)) for load,edge in zip(reference.edge_loads,self.scenario.edges)]
            peak=max(ratios,default=Decimal(0))
            if peak and demand_factor:
                required,required_status=_threshold(peak*Decimal.from_float(demand_factor)/Decimal.from_float(target_utilization))
            else:
                required,required_status=0.0,"no_positive_projected_load"
            if peak:
                ceiling,ceiling_status=_threshold(Decimal.from_float(capacity_factor)*Decimal.from_float(target_utilization)/peak)
            else:
                ceiling,ceiling_status=None,"no_positive_edge_load"
        return Projection(demand_factor=demand_factor,capacity_factor=capacity_factor,target_utilization=target_utilization,distance=distance,pressure=pressure,max_utilization=max(utilizations,default=0.0),overloaded_edges=sum(u>1+1e-12 for u in utilizations),above_target_edges=sum(u>target_utilization+1e-12 for u in utilizations),excess_tasks=excess,required_capacity_factor=required,capacity_requirement_status=required_status,maximum_demand_factor=ceiling,demand_ceiling_status=ceiling_status,edge_loads=loads,edge_utilizations=utilizations)

    def sweep(self,*,demand_factors=(0.5,0.75,1.0,1.25,1.5,2.0),capacity_factors=(0.5,1.0,1.5,2.0),target_utilization=1.0):
        return tuple(self.project(demand_factor=demand,capacity_factor=capacity,target_utilization=target_utilization) for capacity in capacity_factors for demand in demand_factors)
