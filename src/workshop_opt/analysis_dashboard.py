"""Focused UI for physical bottlenecks and explicit fixed-route scenarios."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from .analysis import SolutionAnalysis
from .analysis_artifacts import analysis_zip,sweep_axes,pressure_grid
from .domain import ValidationError
from .visualization import layout_figure


def render_analysis(scenario,evaluation,result=None):
    analysis=SolutionAnalysis(scenario,evaluation)
    st.subheader("哪些通道在承受集中负载？")
    st.caption("统计双向共享的物理通道；贡献任务量之和与该通道实际负载一致。此处始终对应上方当前选中的布局方案。")
    if analysis.channels:
        channels={row.edge_id:row for row in analysis.channels}
        edge_id=st.selectbox("查看物理通道",list(channels),format_func=lambda key:f"{key} · 利用率 {channels[key].utilization:.0%} · {channels[key].load:g}/{channels[key].capacity:g} 次/h",key="bottleneck_edge")
        contributors=analysis.contributors(edge_id)
        options=[None]+[row.route_index for row in contributors]
        labels={row.route_index:f"{row.source} → {row.target} · {row.load:g} 次/h（占 {row.share:.0%}）" for row in contributors}
        route_index=st.selectbox("高亮该通道的贡献任务",options,format_func=lambda k:"查看通道总体" if k is None else labels[k],key="bottleneck_route")
        left,right=st.columns([1.3,1])
        with left:
            st.plotly_chart(layout_figure(scenario,evaluation,route_index,True,edge_id),width="stretch",key="bottleneck-layout")
            st.caption("紫色：所选物理通道；橙色：所选任务的完整路径。")
        with right:
            selected=channels[edge_id]
            st.metric("所选通道共享负载",f"{selected.load:g} 次/h")
            st.caption(f"容量 {selected.capacity:g} 次/h，超额 {selected.excess:g} 次/h；贡献整体压力指标的 {selected.pressure_fraction:.1%}。")
            st.dataframe(pd.DataFrame([dict(起点=row.source,终点=row.target,通道任务量=row.load,占比=f"{row.share:.1%}",全路径米=row.route_distance_m) for row in contributors]),hide_index=True,width="stretch")
        with st.expander("全部通道负载明细"):
            st.dataframe(pd.DataFrame([dict(通道=row.edge_id,每小时任务量=row.load,每小时容量=row.capacity,利用率=row.utilization,超额任务量=row.excess,压力占比=row.pressure_fraction) for row in analysis.channels]),hide_index=True,width="stretch")
    else:
        st.info("此场景没有物理通道；当前方案没有通道负载可供诊断。")
    st.subheader("需求或容量变化后，现有路径还能承受吗？")
    st.info("以下保持当前设备分配和全部物流路径不变，只统一缩放任务量与通道容量；不会重新寻路或优化，也不预测真实排队时间。")
    a,b,c=st.columns(3)
    demand=a.slider("需求倍率",0.0,3.0,1.0,0.05,key="analysis_demand")
    capacity=b.slider("通道容量倍率",0.25,5.0,1.0,0.05,key="analysis_capacity")
    target=c.selectbox("利用率目标",[1.0,0.8],format_func=lambda value:f"{value:.0%}",key="analysis_target")
    try:
        projected=analysis.project(demand_factor=demand,capacity_factor=capacity,target_utilization=target)
    except ValidationError as exc:
        st.error(str(exc))
        return
    one,two,three=st.columns(3)
    one.metric("固定路径预测运输距离",f"{projected.distance:,.0f}")
    one.caption("单位 task·m/h；按给定每小时任务量累计。")
    two.metric("固定路径预测压力",f"{projected.pressure:.2f}")
    three.metric("固定路径预测最大利用率",f"{projected.max_utilization:.0%}")
    three.caption(f"{projected.overloaded_edges} 条超过容量；{projected.above_target_edges} 条高于目标")
    if projected.required_capacity_factor is not None:
        st.caption(f"以原始输入为倍率 1：当需求为 {demand:g} 倍时，要使这组路径最大利用率不超过 {target:.0%}，统一容量倍率至少为 {projected.required_capacity_factor:.3g}。这是固定路径阈值，不是所有布局的最小扩容证明。")
    else:
        st.caption("所需统一容量倍率超出浮点数可表示范围，不能用一个有限数值报告。")
    if projected.maximum_demand_factor is not None:
        st.caption(f"在所选 {capacity:g} 倍容量下，相同任务构成可承载的需求倍率上限为 {projected.maximum_demand_factor:.3g}（目标 {target:.0%}）。")
    elif projected.demand_ceiling_status=="no_positive_edge_load":
        st.caption("当前任务构成与路径没有正的通道负载，因此没有有限的需求倍率上限；不能将其外推到新增运输任务。")
    else:
        st.caption("该固定路径需求上限超出浮点数可表示的范围，不显示为无穷数。")
    demands,capacities=sweep_axes(demand,capacity)
    grid=pressure_grid(analysis,demands,capacities,target)
    mapping={(row["demand_factor"],row["capacity_factor"]):row["max_utilization"] for row in grid}
    values=[[mapping[(d,c)] for d in demands] for c in capacities]
    if any(row["status"]!="finite" for row in grid):
        st.caption("空白网格点表示数值超出可表示范围；当前所选组合仍按上方指标单独验证。")
    color_max=max(1.0,max((value for row in values for value in row if value is not None),default=0.0))
    fig=go.Figure(go.Heatmap(x=demands,y=capacities,z=values,zmin=0,zmax=color_max,colorscale="Cividis",colorbar=dict(title="最大利用率",tickformat=".0%"),hovertemplate="需求 ×%{x:.2f}<br>容量 ×%{y:.2f}<br>最大利用率 %{z:.0%}<extra></extra>"))
    fig.add_trace(go.Scatter(x=[demand],y=[capacity],mode="markers",marker=dict(symbol="circle",size=13,color="white",line=dict(color="#172E46",width=2)),name="当前倍率组合",hoverinfo="skip"))
    fig.update_layout(height=330,xaxis_title="需求倍率 · 相对原始输入",yaxis_title="通道容量倍率 · 相对原始输入",margin=dict(l=20,r=15,t=20,b=25),paper_bgcolor="white",font=dict(color="#32465B"))
    st.plotly_chart(fig,width="stretch",key="fixed-route-pressure-map")
    source=None if result is None else dict(algorithm=result.algorithm,seed=result.seed,budget=result.budget,config=result.config)
    st.download_button("下载当前方案的瓶颈与压力分析包",analysis_zip(analysis,demand_factor=demand,capacity_factor=capacity,target_utilization=target,source_run=source),file_name="workshop-analysis.zip",mime="application/zip",key="analysis-download")
    st.caption("分析包含原始输入、所选方案、通道明细、贡献任务和倍率网格；不会替换优化运行包，也不会把比例推演写成新优化结果。")
