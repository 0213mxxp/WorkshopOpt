"""Validated physical model. Coordinates: bottom-left origin, metres."""
from dataclasses import dataclass, asdict
from math import isfinite, hypot

ALPHAS = (0.0, 0.5, 1.0, 2.0, 4.0)


class ValidationError(ValueError):
    pass


def number(value, label, *, positive=False, nonnegative=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValidationError(f"{label} 必须是有限数值")
    if abs(value) > 1e9 or positive and value < 1e-6 or nonnegative and value < 0:
        raise ValidationError(f"{label} 超出数值范围（绝对值最多 1e9，正尺寸/容量最少 1e-6）")


@dataclass(frozen=True)
class Machine:
    id: str
    name: str
    width: float
    height: float


@dataclass(frozen=True)
class Slot:
    id: str
    x: float
    y: float
    width: float
    height: float
    access_node: str


@dataclass(frozen=True)
class Node:
    id: str
    x: float
    y: float


@dataclass(frozen=True)
class Edge:
    id: str
    source: str
    target: str
    capacity: float


@dataclass(frozen=True)
class Flow:
    source: str
    target: str
    demand: float


@dataclass(frozen=True)
class Genome:
    # At each slot index, the index of its assigned machine.
    order: tuple[int, ...]
    alpha_index: int = 0


def crosses_interior(a, b, rect):
    """Open rectangle intersection (boundary travel is permitted)."""
    eps = 1e-8
    lo, hi = 0.0, 1.0
    for start, delta, minimum, maximum in (
        (a.x, b.x-a.x, rect.x+eps, rect.x+rect.width-eps),
        (a.y, b.y-a.y, rect.y+eps, rect.y+rect.height-eps),
    ):
        if abs(delta) < eps:
            if not minimum < start < maximum:
                return False
        else:
            p, q = sorted(((minimum-start)/delta, (maximum-start)/delta))
            lo, hi = max(lo, p), min(hi, q)
            if lo > hi:
                return False
    return lo <= hi


@dataclass(frozen=True)
class Scenario:
    id: str
    width: float
    height: float
    machines: tuple[Machine, ...]
    slots: tuple[Slot, ...]
    nodes: tuple[Node, ...]
    edges: tuple[Edge, ...]
    flows: tuple[Flow, ...]
    initial_assignment: tuple[str, ...]
    data_source: str = "synthetic"
    schema_version: str = "1.0"
    generator_seed: int | None = None

    def __post_init__(self):
        self.validate()
        combined = {}
        for flow in self.flows:
            pair = (flow.source,flow.target)
            combined[pair] = combined.get(pair,0.0)+float(flow.demand)
        for demand in combined.values():
            number(demand,"合并后的物流需求",nonnegative=True)
        object.__setattr__(self,"flows",tuple(Flow(a,b,q) for (a,b),q in sorted(combined.items())))

    def fits(self, machine, slot):
        m, s = self.machines[machine], self.slots[slot]
        return m.width <= s.width+1e-9 and m.height <= s.height+1e-9

    def initial_genome(self):
        ids = {m.id: i for i, m in enumerate(self.machines)}
        return Genome(tuple(ids[m] for m in self.initial_assignment), 0)

    def validate(self):
        if self.generator_seed is not None and (type(self.generator_seed) is not int or not 0 <= self.generator_seed <= 2**32-1):
            raise ValidationError("generator_seed 必须为 0～2^32-1 的整数或 null")
        if self.schema_version != "1.0":
            raise ValidationError("不支持的 schema_version；需要 1.0")
        if not isinstance(self.id, str) or not self.id or len(self.id) > 120:
            raise ValidationError("场景 id 不能为空或过长")
        if self.data_source not in {"synthetic", "user_provided"}:
            raise ValidationError("data_source 必须为 synthetic 或 user_provided")
        number(self.width, "车间宽度", positive=True)
        number(self.height, "车间高度", positive=True)
        if not 1 <= len(self.machines) <= 40 or len(self.slots) != len(self.machines):
            raise ValidationError("需要 1～40 台设备，且设备数与工位数相等")
        if not 1 <= len(self.nodes) <= 400 or len(self.edges) > 1000 or len(self.flows) > 1600:
            raise ValidationError("节点、通道或物流条目数量超出限制")
        for label, items in (("设备", self.machines), ("工位", self.slots), ("节点", self.nodes), ("通道", self.edges)):
            ids = [x.id for x in items]
            if any(not isinstance(x, str) or not x or len(x) > 100 for x in ids) or len(set(ids)) != len(ids):
                raise ValidationError(f"{label} id 为空、过长或重复")
        for m in self.machines:
            number(m.width, "设备宽度", positive=True)
            number(m.height, "设备高度", positive=True)
            if not isinstance(m.name, str) or len(m.name)>200:
                raise ValidationError("设备名称必须为不超过 200 字符的文本")
        node_map = {n.id: n for n in self.nodes}
        for n in self.nodes:
            number(n.x, "节点 x", nonnegative=True)
            number(n.y, "节点 y", nonnegative=True)
            if n.x > self.width or n.y > self.height:
                raise ValidationError("通道节点超出车间边界")
        for s in self.slots:
            for value, label in ((s.x,"工位 x"),(s.y,"工位 y")):
                number(value,label,nonnegative=True)
            number(s.width,"工位宽度",positive=True)
            number(s.height,"工位高度",positive=True)
            if s.x+s.width > self.width+1e-9 or s.y+s.height > self.height+1e-9:
                raise ValidationError("工位超出车间边界")
            if s.access_node not in node_map:
                raise ValidationError("工位缺少有效接入节点")
            p = node_map[s.access_node]
            inside = s.x-1e-8 <= p.x <= s.x+s.width+1e-8 and s.y-1e-8 <= p.y <= s.y+s.height+1e-8
            boundary = min(abs(p.x-s.x),abs(p.x-s.x-s.width),abs(p.y-s.y),abs(p.y-s.y-s.height)) < 1e-8
            if not inside or not boundary:
                raise ValidationError("工位接入节点必须位于工位边界")
        for i,s in enumerate(self.slots):
            for t in self.slots[i+1:]:
                if max(s.x,t.x) < min(s.x+s.width,t.x+t.width)-1e-9 and max(s.y,t.y) < min(s.y+s.height,t.y+t.height)-1e-9:
                    raise ValidationError("候选工位相互重叠")
            for n in self.nodes:
                if s.x+1e-8 < n.x < s.x+s.width-1e-8 and s.y+1e-8 < n.y < s.y+s.height-1e-8:
                    raise ValidationError("通道节点进入工位内部")
        pairs = set()
        adjacency = {n: [] for n in node_map}
        for e in self.edges:
            number(e.capacity,"通道容量",positive=True)
            if e.source not in node_map or e.target not in node_map or e.source == e.target:
                raise ValidationError("通道端点无效或存在自环")
            pair = tuple(sorted((e.source,e.target)))
            if pair in pairs:
                raise ValidationError("重复物理通道；双向容量应使用同一条边")
            pairs.add(pair)
            a,b = node_map[e.source], node_map[e.target]
            if hypot(a.x-b.x,a.y-b.y) <= 1e-9:
                raise ValidationError("通道长度必须大于零")
            if any(crosses_interior(a,b,s) for s in self.slots):
                raise ValidationError("通道穿越工位内部")
            adjacency[e.source].append(e.target)
            adjacency[e.target].append(e.source)
        mids = {m.id for m in self.machines}
        for f in self.flows:
            number(f.demand,"物流需求",nonnegative=True)
            if f.source not in mids or f.target not in mids or (f.source == f.target and f.demand != 0):
                raise ValidationError("物流设备引用无效或自流转需求非零")
        if len(self.initial_assignment) != len(self.machines) or set(self.initial_assignment) != mids:
            raise ValidationError("初始设备分配必须是设备 id 的一一映射")
        for s,m in enumerate(self.initial_genome().order):
            if not self.fits(m,s):
                raise ValidationError("初始工位无法容纳设备；需要尺寸可行的分配")
        if any(f.demand > 0 for f in self.flows):
            seen = {self.slots[0].access_node}
            pending = list(seen)
            while pending:
                for n in adjacency[pending.pop()]:
                    if n not in seen:
                        seen.add(n)
                        pending.append(n)
            if any(s.access_node not in seen for s in self.slots):
                raise ValidationError("有物流需求时，全部候选工位必须通过通道连通")

    def as_dict(self):
        data = asdict(self)
        for key in ("width","height"):
            data[key] = float(data[key])
        fields = {"machines":("width","height"),"slots":("x","y","width","height"),"nodes":("x","y"),"edges":("capacity",),"flows":("demand",)}
        for collection,names in fields.items():
            for row in data[collection]:
                for name in names:
                    row[name] = float(row[name])
        return data
