"""One shared evaluator for algorithms, UI, exports and verification."""
from dataclasses import dataclass, asdict
from collections import OrderedDict
from .domain import Genome, ALPHAS, ValidationError
from .routing import Router


@dataclass(frozen=True)
class Route:
    source: str
    target: str
    demand: float
    nodes: tuple[str,...]
    edges: tuple[str,...]
    distance: float


@dataclass(frozen=True)
class Evaluation:
    genome: Genome
    distance: float
    pressure: float
    edge_loads: tuple[float,...]
    max_utilization: float
    overloaded_edges: int
    excess_tasks: float
    routes: tuple[Route,...]

    @property
    def objectives(self):
        return self.distance,self.pressure

    def as_dict(self):
        return asdict(self)


class Evaluator:
    def __init__(self,scenario,cache_size=256):
        if cache_size is not None and (type(cache_size) is not int or cache_size<0):
            raise ValidationError("缓存条目数必须为非负整数或 None")
        self.cache_size=cache_size
        self.cache_items=0
        self.scenario = scenario
        self.router = Router(scenario)
        machine_index = {m.id:i for i,m in enumerate(scenario.machines)}
        self.demands = [(machine_index[f.source],machine_index[f.target],float(f.demand),f.source,f.target) for f in sorted(scenario.flows,key=lambda f:(-f.demand,f.source,f.target)) if f.demand > 0]
        self.cache = OrderedDict()

    def evaluate(self,genome):
        if not isinstance(genome,Genome) or type(genome.order) is not tuple or any(type(i) is not int for i in genome.order) or type(genome.alpha_index) is not int:
            raise ValidationError("布局和路由参数必须使用整数编码")
        if genome in self.cache:
            self.cache.move_to_end(genome)
            return self.cache[genome]
        s,r = self.scenario,self.router
        n = len(s.machines)
        if len(genome.order) != n or set(genome.order) != set(range(n)) or any(type(i) is not int for i in genome.order):
            raise ValidationError("布局必须是完整设备排列")
        if type(genome.alpha_index) is not int or not 0 <= genome.alpha_index < len(ALPHAS):
            raise ValidationError("路由参数不合法")
        if any(not s.fits(m,k) for k,m in enumerate(genome.order)):
            raise ValidationError("设备尺寸与所分配工位不兼容")
        positions = [0]*n
        for slot,machine in enumerate(genome.order):
            positions[machine] = r.slot_nodes[slot]
        loads = [0.0]*len(s.edges)
        routes = []
        distance = 0.0
        for i,j,q,source,target in self.demands:
            nodes,edges,length = r.path(positions[i],positions[j],loads,q,ALPHAS[genome.alpha_index])
            distance += q*length
            for edge in edges:
                loads[edge] += q
            routes.append(Route(source,target,q,tuple(r.nodes[k].id for k in nodes),tuple(s.edges[k].id for k in edges),length))
        utilizations = [load/cap for load,cap in zip(loads,r.capacities)]
        result = Evaluation(genome,distance,sum(u*u for u in utilizations),tuple(loads),max(utilizations,default=0.0),sum(u>1+1e-12 for u in utilizations),sum(max(0.0,load-cap) for load,cap in zip(loads,r.capacities)),tuple(routes))
        if self.cache_size!=0:
            weight=self._cache_weight(result)
            if self.cache_size is None or weight<=250000:
                self.cache[genome]=result
                self.cache_items+=weight
                while self.cache_size is not None and (len(self.cache)>self.cache_size or self.cache_items>250000):
                    _,evicted=self.cache.popitem(last=False)
                    self.cache_items-=self._cache_weight(evicted)
        return result

    @staticmethod
    def _cache_weight(result):
        # Bound stored route references as well as entry count for dense inputs.
        return 1+len(result.genome.order)+len(result.edge_loads)+sum(8+len(r.nodes)+len(r.edges) for r in result.routes)
