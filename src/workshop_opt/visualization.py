"""Interactive visualizations; all metrics come from the shared evaluator."""
import plotly.graph_objects as go
from .domain import ALPHAS, ValidationError

PALETTE = ["#A3B5C4","#6BB5AD","#168A90","#E2B96C","#C87947"]


def layout_figure(scenario,evaluation,route_index=None,heat=True,edge_id=None):
    fig = go.Figure()
    nodes = {n.id:n for n in scenario.nodes}
    for k,e in enumerate(scenario.edges):
        a,b = nodes[e.source],nodes[e.target]
        utilization = evaluation.edge_loads[k]/e.capacity
        level = 0 if utilization<0.25 else 1 if utilization<0.5 else 2 if utilization<1 else 3 if utilization<1.5 else 4
        color = PALETTE[level] if heat else "#C5D0DC"
        fig.add_trace(go.Scatter(x=[a.x,b.x],y=[a.y,b.y],mode="lines",line=dict(color=color,width=2.5 if utilization<1 else 4),hovertemplate=f"{e.id}<br>任务量 {evaluation.edge_loads[k]:.1f}/h<br>容量 {e.capacity:g}/h<br>利用率 {utilization:.1%}<extra></extra>",showlegend=False))
    if edge_id is not None:
        edge=next((e for e in scenario.edges if e.id==edge_id),None)
        if edge is None:
            raise ValidationError("所选通道不存在")
        a,b=nodes[edge.source],nodes[edge.target]
        fig.add_trace(go.Scatter(x=[a.x,b.x],y=[a.y,b.y],mode="lines",line=dict(color="#7456A4",width=9),hovertemplate=f"所选共享通道 {edge.id}<extra></extra>",showlegend=False))
    for slot,m in zip(scenario.slots,evaluation.genome.order):
        machine = scenario.machines[m]
        fig.add_shape(type="rect",x0=slot.x,y0=slot.y,x1=slot.x+slot.width,y1=slot.y+slot.height,fillcolor="#EEF3F8",line=dict(color="#CFDCE7",width=1,dash="dot"),layer="below")
        cx,cy = slot.x+slot.width/2,slot.y+slot.height/2
        fig.add_shape(type="rect",x0=cx-machine.width/2,y0=cy-machine.height/2,x1=cx+machine.width/2,y1=cy+machine.height/2,fillcolor="#DFECEF",line=dict(color="#66979D",width=1.3),layer="below")
        fig.add_trace(go.Scatter(x=[cx],y=[cy],mode="text",text=[machine.id],textfont=dict(size=11,color="#1E5263"),hovertemplate=f"{machine.name}<br>工位 {slot.id}<br>设备 {machine.width:g} × {machine.height:g} m<extra></extra>",showlegend=False))
    if route_index is not None and (type(route_index) is not int or not 0<=route_index<len(evaluation.routes)):
        raise ValidationError("所选运输任务不存在")
    if route_index is not None:
        route = evaluation.routes[route_index]
        points = [nodes[n] for n in route.nodes]
        fig.add_trace(go.Scatter(x=[p.x for p in points],y=[p.y for p in points],mode="lines+markers",line=dict(color="#D48735",width=5),marker=dict(size=5,color="#D48735"),hovertemplate=f"{route.source} → {route.target}<br>{route.demand:g} 次/h · {route.distance:g} m<extra></extra>",showlegend=False))
        if len(points)>1:
            a,b = points[-2:]
            fig.add_annotation(x=b.x,y=b.y,ax=a.x,ay=a.y,xref="x",yref="y",axref="x",ayref="y",showarrow=True,arrowcolor="#D48735",arrowwidth=3,arrowhead=2)
    fig.update_layout(height=390,margin=dict(l=12,r=12,t=12,b=12),paper_bgcolor="white",plot_bgcolor="white",font=dict(family="Microsoft YaHei, Arial, sans-serif",color="#32465B",size=11),xaxis=dict(title="x / m",range=[-1.5,scenario.width+1.5],showgrid=False,zeroline=False),yaxis=dict(title="y / m",range=[-1.5,scenario.height+1.5],showgrid=False,zeroline=False,scaleanchor="x",scaleratio=1),dragmode="pan")
    return fig


def pareto_figure(result,selected):
    fig = go.Figure()
    points = sorted(result.pareto,key=lambda e:e.distance)
    fig.add_trace(go.Scatter(x=[e.distance for e in points],y=[e.pressure for e in points],mode="lines+markers",name="已发现非支配方案",line=dict(color="#76ADA8",width=1,dash="dot"),marker=dict(size=9,color="#168A90"),hovertemplate="物流距离 %{x:,.1f}<br>负载压力 %{y:.3f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=[result.baseline.distance],y=[result.baseline.pressure],mode="markers",name="初始方案",marker=dict(size=12,symbol="diamond",color="#91A0AF")))
    fig.add_trace(go.Scatter(x=[selected.distance],y=[selected.pressure],mode="markers",name="当前方案",marker=dict(size=15,symbol="circle-open",color="#D48735",line=dict(width=3))))
    fig.update_layout(height=340,xaxis_title="需求加权物流距离 / task·m/h",yaxis_title="通道负载压力 / 无量纲",paper_bgcolor="white",plot_bgcolor="#F8FAFC",margin=dict(l=20,r=15,t=20,b=25),legend=dict(orientation="h",y=1.15),font=dict(color="#32465B"))
    return fig


def convergence_figure(result):
    fig = go.Figure(go.Scatter(x=[h["evaluation"] for h in result.history],y=[h["best_score"] for h in result.history],mode="lines",line=dict(color="#168A90",width=2.5),fill="tozeroy",fillcolor="rgba(22,138,144,0.06)"))
    fig.update_layout(height=340,xaxis_title="累计目标评价次数",yaxis_title="历史最佳归一化综合目标 ↓",paper_bgcolor="white",plot_bgcolor="#F8FAFC",margin=dict(l=20,r=15,t=20,b=25),font=dict(color="#32465B"))
    return fig
