"""Stable Dijkstra on physical edges with shared bidirectional capacity."""
from heapq import heappop, heappush
from math import hypot
from .domain import ValidationError


class Router:
    def __init__(self,scenario):
        self.nodes = sorted(scenario.nodes,key=lambda n:n.id)
        self.index = {n.id:i for i,n in enumerate(self.nodes)}
        self.adj = [[] for _ in self.nodes]
        self.lengths,self.capacities = [],[]
        for k,e in enumerate(scenario.edges):
            a,b = self.index[e.source],self.index[e.target]
            length = hypot(self.nodes[a].x-self.nodes[b].x,self.nodes[a].y-self.nodes[b].y)
            self.lengths.append(length)
            self.capacities.append(float(e.capacity))
            self.adj[a].append((b,k,length))
            self.adj[b].append((a,k,length))
        for neighbors in self.adj:
            neighbors.sort()
        self.slot_nodes = [self.index[s.access_node] for s in scenario.slots]
        self.cache = {}

    def path(self,start,end,loads,q,alpha):
        if alpha == 0 and (start,end) in self.cache:
            return self.cache[(start,end)]
        count = len(self.adj)
        distances = [float("inf")]*count
        previous = [None]*count
        distances[start] = 0.0
        queue = [(0.0,start)]
        # Computing one cost per physical edge avoids recomputing it per direction.
        if alpha:
            costs = [d*(1+alpha*((load+q)/cap)**2) for d,load,cap in zip(self.lengths,loads,self.capacities)]
        else:
            costs = self.lengths
        while queue:
            distance,u = heappop(queue)
            if distance != distances[u]:
                continue
            if u == end:
                break
            for v,k,_ in self.adj[u]:
                new = distance+costs[k]
                if new < distances[v]-1e-12:
                    distances[v] = new
                    previous[v] = (u,k)
                    heappush(queue,(new,v))
        if distances[end] == float("inf"):
            raise ValidationError("设备之间不存在物流路径")
        nodes,edges = [end],[]
        u = end
        while u != start:
            u,k = previous[u]
            nodes.append(u)
            edges.append(k)
        result = (tuple(reversed(nodes)),tuple(reversed(edges)),sum(self.lengths[k] for k in edges))
        if alpha == 0:
            self.cache[(start,end)] = result
        return result
