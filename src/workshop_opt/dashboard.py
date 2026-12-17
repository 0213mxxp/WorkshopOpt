"""Chinese local research dashboard; computation stays in the package API."""
from dataclasses import asdict
import json
from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st
from . import __version__
from .algorithms import optimize
from .artifacts import solution_zip
from .reroute_dashboard import render_reroute
from .domain import ALPHAS, ValidationError
from .evaluation import Evaluator
from .io import load_scenario, scenario_hash, scenario_zip
from .scenarios import generate_scenario
from .visualization import layout_figure, pareto_figure, convergence_figure
from .analysis_dashboard import render_analysis
from .planning_dashboard import render_planning,render_studies

ROOT = Path(__file__).resolve().parents[2]
LABELS = {"NSGA-II · 多目标优化":"nsga2","模拟退火 · SA":"sa","遗传算法 · GA":"ga","贪心参考":"greedy"}

STYLE = """
<style>
.stApp {background:#F4F7FA;color:#24364A;}
[data-testid="stSidebar"] {background:#14283F;}
[data-testid="stSidebar"] h1,[data-testid="stSidebar"] h2,[data-testid="stSidebar"] h3,
[data-testid="stSidebar"] p,[data-testid="stSidebar"] label {color:#E4EEF5;}
[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] p,
[data-testid="stSidebar"] [data-testid="stFileUploader"] button,
[data-testid="stSidebar"] [data-testid="stFileUploader"] button span {color:#42566E!important;}
.block-container {padding-top:4.2rem;padding-bottom:3rem;max-width:1550px;}
h1 {font-size:2.0rem!important;letter-spacing:-.05em;color:#14283F;}
h2 {font-size:1.25rem!important;color:#14283F;}
h3 {font-size:1.02rem!important;color:#24364A;}
.eyebrow {font-size:11px;letter-spacing:2px;color:#087F8C;font-weight:700;margin-bottom:8px;}
.subtitle {color:#718196;font-size:14px;margin-bottom:20px;}
.brand {font-size:24px;letter-spacing:-1px;font-weight:750;color:white;margin:0 0 4px;}
.brand small {color:#6CC5C2;font-weight:500;}
.badge {display:inline-block;background:#E6F2EF;color:#28736C;font-size:11px;padding:5px 10px;border-radius:5px;margin:0 5px 16px 0;}
[data-testid="stMetric"] {background:white;padding:17px 20px;border:1px solid #E0E7EF;border-radius:10px;}
[data-testid="stMetricLabel"] {color:#718196;font-size:12px;}
[data-testid="stMetricValue"] {color:#18334B;font-size:1.65rem;}
.stButton > button[kind="primary"] {background:#087F8C;border-color:#087F8C;border-radius:7px;}
[data-testid="stTabs"] [data-baseweb="tab-list"] {gap:20px;border-bottom:1px solid #DDE5ED;}
[data-testid="stTabs"] [data-baseweb="tab"] {font-size:14px;}
.stPlotlyChart {border-radius:9px;overflow:hidden;border:1px solid #E0E7EF;}
</style>
"""


def gain(base,value):
    return f"{(1-value/base)*100:+.1f}% 改善" if base else "不适用：基准为零"


def metrics(baseline,selected,result):
    columns = st.columns(4)
    columns[0].metric("需求加权物流距离 · task·m/h",f"{selected.distance:,.0f}",gain(baseline.distance,selected.distance) if result else None,delta_color="off")
    columns[1].metric("通道负载压力 · 无量纲",f"{selected.pressure:.2f}",gain(baseline.pressure,selected.pressure) if result else None,delta_color="off")
    columns[2].metric("最大通道利用率",f"{selected.max_utilization:.0%}",f"{selected.overloaded_edges} 条超容量通道",delta_color="off")
    columns[3].metric("非支配方案 / 目标评价",f"{len(result.pareto) if result else '—'} / {result.evaluations if result else '—'}",f"计算用时 {result.elapsed_s:.2f} s" if result else "等待运行",delta_color="off")


def experiment_tab():
    choices = {"算法对比 · 6 场景 × 10 种子":"benchmark","参数敏感性 · 种群与变异率":"sensitivity","消融 · 联合布局路由 / 仅布局":"ablation"}
    name = st.selectbox("实验数据集",list(choices))
    directory = ROOT/"outputs"/choices[name]
    if not (directory/"raw.csv").exists():
        st.info("此实验尚未运行；可在命令行按文档执行。")
        return
    frame = pd.read_csv(directory/"raw.csv")
    st.caption(f"读取实际运行记录 {len(frame)} 条；基准与贪心是确定性方案。误差统计为跨种子标准差。")
    scenario = st.selectbox("实验场景",sorted(frame.scenario.unique()))
    sample = frame[frame.scenario == scenario]
    if choices[name] == "sensitivity":
        fig = px.box(sample,x="population",y="score",color="algorithm",points="all",facet_col="mutation_rate",labels={"score":"归一化综合目标 ↓","population":"种群规模","mutation_rate":"变异率"},color_discrete_sequence=["#788EA6","#087F8C"])
    else:
        sample = sample.copy()
        sample["method"] = sample.algorithm if choices[name] == "benchmark" else sample.fixed_alpha.map({"joint":"联合优化","0":"仅布局"})
        fig = px.box(sample,x="method",y="score",color="method",points="all",labels={"score":"归一化综合目标 ↓","method":"方法"},color_discrete_sequence=["#B6C1CE","#D1B585","#819AB0","#3A9D94","#087F8C"])
    fig.update_layout(height=350,showlegend=False,paper_bgcolor="white",plot_bgcolor="white",margin=dict(l=15,r=15,t=30,b=20))
    st.plotly_chart(fig,width="stretch",key="experiment-chart")
    aggregation = sample.groupby(["algorithm","fixed_alpha"],dropna=False).agg(运行次数=("seed","count"),综合目标均值=("score","mean"),综合目标标准差=("score","std"),物流距离改善均值=("distance_gain_pct","mean"),负载压力改善均值=("pressure_gain_pct","mean"),平均超体积=("hypervolume","mean"))
    st.dataframe(aggregation.round(4),width="stretch")
    st.download_button("下载实验原始结果 CSV",frame.to_csv(index=False).encode("utf-8-sig"),file_name=f"{choices[name]}-raw.csv",mime="text/csv")
    st.caption("只在同一场景、统一归一化尺度和参考点下比较 hypervolume；这些结果来自仿真，不能外推为真实工厂收益。")


def main():
    st.set_page_config(page_title="WorkshopOpt · 车间优化工作台",page_icon="◈",layout="wide",initial_sidebar_state="expanded")
    st.markdown(STYLE,unsafe_allow_html=True)
    with st.sidebar:
        st.markdown('<div class="brand">Workshop<small>Opt</small></div>',unsafe_allow_html=True)
        st.caption(f"布局 × 路由 × 可复现实验 · v{__version__}")
        st.divider()
        st.subheader("01 / 选择场景")
        has_upload=st.session_state.get("uploaded_scenario") is not None
        n = st.selectbox("内置设备规模",[6,12,20],index=1,key="machine_count",disabled=has_upload)
        capacity = st.selectbox("内置通道容量情景",["瓶颈容量","普通容量"],key="capacity",disabled=has_upload)
        uploaded = st.file_uploader("导入自定义场景 ZIP",type=["zip"],key="uploaded_scenario",help="包含 scenario.json、machines.csv、flows.csv；最多 4 MB。导入后使用文件数据，清除上传才能切换内置实例。")
        if uploaded is not None:
            st.caption("当前使用上传文件；清除上传后可切换内置场景。")
        try:
            scenario = load_scenario(uploaded.getvalue()) if uploaded is not None else generate_scenario(n,capacity=="瓶颈容量",42)
        except ValidationError as exc:
            st.error(str(exc))
            st.stop()
        sid = scenario_hash(scenario)
        if st.session_state.get("scenario_hash") != sid:
            st.session_state["scenario_hash"] = sid
            st.session_state.pop("result",None)
            st.session_state.pop("solution_choice",None)
            # Deleting widget keys can reconnect the browser's old value.
            # Explicit defaults reset real browser state on a new scenario.
            for key in ("analysis_demand","analysis_capacity","analysis_target"):
                st.session_state[key] = 1.0
            for key in ("analysis_token","bottleneck_edge","bottleneck_route"):
                st.session_state.pop(key,None)
        st.caption(f"{len(scenario.machines)} 台设备 · {len(scenario.edges)} 条物理通道")
        st.subheader("02 / 优化配置")
        with st.form("run_config"):
            algorithm_label = st.selectbox("优化算法",list(LABELS),key="algorithm")
            budget = st.select_slider("目标评价预算",[100,250,500,1000,2000,5000],value=500,key="budget")
            seed = st.number_input("随机种子",min_value=0,max_value=2**32-1,value=42,step=1,key="seed")
            weight = st.slider("物流距离权重 w",0.0,1.0,0.5,0.05,help="另一目标权重为 1-w；仅影响标量算法与代表方案选择。")
            population = st.select_slider("种群规模 · GA / NSGA-II",[20,40,80],value=40)
            mutation_rate = st.slider("变异率 · GA / NSGA-II",0.0,1.0,0.15,0.05)
            submitted = st.form_submit_button("运行优化",type="primary",width="stretch")
        if submitted:
            st.session_state.pop("result",None)
            st.session_state.pop("solution_choice",None)
            try:
                with st.spinner("正在计算布局、分配物流路径并筛选方案…"):
                    st.session_state["result"] = optimize(scenario,LABELS[algorithm_label],seed=int(seed),budget=int(budget),population=int(population),mutation_rate=float(mutation_rate),weight=float(weight))
                st.session_state.pop("solution_choice",None)
            except ValidationError as exc:
                st.error(str(exc))
        st.divider()
        st.caption("模型边界：固定工位 · 双向共享容量\n稳态流量代理，不含车辆时间级调度。")
    result = st.session_state.get("result")
    baseline = result.baseline if result else Evaluator(scenario).evaluate(scenario.initial_genome())
    st.markdown('<div class="eyebrow">REPRODUCIBLE OPERATIONS RESEARCH</div>',unsafe_allow_html=True)
    st.title("车间布局与物流优化工作台")
    st.markdown('<div class="subtitle">在同一张通道网络上，寻找物流距离与容量压力之间的更好权衡。</div>',unsafe_allow_html=True)
    source = "仿真数据 · SYNTHETIC" if scenario.data_source == "synthetic" else "用户提供数据 · 来源由提供者声明"
    st.markdown(f'<span class="badge">{source}</span><span class="badge">固定候选工位</span><span class="badge">双目标评价</span>',unsafe_allow_html=True)
    selected = baseline
    if result:
        options = ["综合代表方案"]+[f"Pareto {i+1} · 距离 {e.distance:,.0f} / 压力 {e.pressure:.2f}" for i,e in enumerate(result.pareto)]
        choice = st.selectbox("查看优化方案",range(len(options)),format_func=lambda i:options[i],key="solution_choice")
        selected = result.best if choice == 0 else result.pareto[choice-1]
    analysis_token=(sid,selected.genome.order,selected.genome.alpha_index)
    if st.session_state.get("analysis_token")!=analysis_token:
        st.session_state["analysis_token"]=analysis_token
        st.session_state.pop("bottleneck_edge",None)
        st.session_state.pop("bottleneck_route",None)
    metrics(baseline,selected,result)
    st.write("")
    tabs = st.tabs(["布局与路径","Pareto 与收敛","数据与约束","实验报告","导出与复现","瓶颈与压力","场景重规划","稳健性实验"])
    with tabs[0]:
        if result is None:
            st.info("选择左侧配置并点击“运行优化”，即可比较初始与优化方案。当前显示初始布局的真实计算指标。")
        route_options = ["全部通道概览"]+[f"{r.source} → {r.target} · {r.demand:g} 次/h" for r in selected.routes]
        c1,c2 = st.columns([3,1])
        route_choice = c1.selectbox("高亮物流任务",range(len(route_options)),format_func=lambda i:route_options[i])
        heat = c2.checkbox("显示通道负载",value=True)
        route_index = route_choice-1 if route_choice else None
        a,b = st.columns(2)
        with a:
            st.subheader("初始布局 / 最短路径")
            st.plotly_chart(layout_figure(scenario,baseline,route_index,heat),width="stretch",key="before")
        with b:
            st.subheader("优化布局 / 当前方案" if result else "候选方案 / 等待优化")
            st.plotly_chart(layout_figure(scenario,selected,route_index,heat),width="stretch",key="after")
        st.caption("通道颜色：灰蓝 <25% · 浅绿 25–50% · 青色 50–100% · 金色 100–150% · 棕色 ≥150%。两图使用相同阈值。")
        if route_index is not None:
            route = selected.routes[route_index]
            st.caption(f"当前路径：{' → '.join(route.nodes)}；长度 {route.distance:g} m。工位矩形为可用空间，内部实框为设备实际尺寸。")
    with tabs[1]:
        if result:
            a,b = st.columns(2)
            with a:
                st.subheader("物流距离与负载压力的权衡")
                st.plotly_chart(pareto_figure(result,selected),width="stretch",key="pareto")
            with b:
                st.subheader("综合目标随评价次数变化")
                st.plotly_chart(convergence_figure(result),width="stretch",key="convergence")
            st.caption(f"实际算法 {result.algorithm.upper()} · 种子 {result.seed} · 固定归一化尺度 {result.scales[0]:,.1f} / {result.scales[1]:.3f} · 当前路由 alpha={ALPHAS[selected.genome.alpha_index]:g}")
            st.caption("连接线只帮助辨认已发现的非支配点，不表示中间布局可行或已求得全局 Pareto 前沿。")
        else:
            st.info("运行优化后显示实际搜索历史与非支配方案。")
    with tabs[2]:
        st.subheader("输入数据与可行性")
        st.success("已通过：字段与单位、工位边界、设备尺寸、通道障碍、共享容量和连通性校验。")
        a,b = st.columns(2)
        with a:
            st.caption("设备与当前工位")
            st.dataframe(pd.DataFrame([dict(设备=scenario.machines[m].id,工位=s.id,设备宽=scenario.machines[m].width,设备高=scenario.machines[m].height) for s,m in zip(scenario.slots,selected.genome.order)]),hide_index=True,width="stretch")
        with b:
            st.caption("有向物流需求 · tasks/h")
            st.dataframe(pd.DataFrame([dict(起点=f.source,终点=f.target,任务量=f.demand) for f in scenario.flows]),hide_index=True,width="stretch")
        st.markdown("**评价定义**：物流距离 = Σ(每小时任务量 × 路径长度)；通道压力 = Σ(双向累计任务量 / 共享容量)²。")
        st.caption("通道利用率超过 100% 表示建模容量不足，不是实测等待时间或碰撞概率。内置数据不是实际工厂记录。")
    with tabs[3]:
        experiment_tab()
    with tabs[4]:
        st.subheader("带输入与配置的可复现实验")
        st.code(f"场景：{scenario.id}\n输入 SHA-256：{sid}",language=None)
        st.download_button("下载当前输入场景 ZIP",scenario_zip(scenario),file_name="scenario.zip",mime="application/zip")
        if result:
            st.download_button("下载完整优化运行包 ZIP",solution_zip(scenario,result),file_name="workshop-run.zip",mime="application/zip",type="primary")
            st.download_button("下载当前所选方案 JSON",json.dumps(dict(input_sha256=sid,evaluation=selected.as_dict()),ensure_ascii=False,indent=2).encode("utf-8"),file_name="selected-solution.json",mime="application/json")
            st.caption("完整运行包中的 best 与 layout.csv 对应算法的综合代表方案；所有 Pareto 方案也包含在 result.json。当前选择可单独导出。")
        st.code("python -m workshop_opt run --input scenario.zip --algorithm nsga2 --seed 42 --budget 500 --out outputs/my-run\npython -m workshop_opt verify outputs/my-run",language="powershell")
        st.caption("原始数模材料主题为定位与路径优化；本系统是相关组合优化经验的车间应用扩展。")

    with tabs[5]:
        render_analysis(scenario,selected,result)
        render_reroute(scenario,selected.genome,prefix="analysis_reroute")

    with tabs[6]:
        render_planning(scenario,selected)
    with tabs[7]:
        render_studies(ROOT)
