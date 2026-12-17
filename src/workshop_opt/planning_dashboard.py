"""Scenario editing and constrained replanning, separate from fixed-route analysis."""
import hashlib,json
from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st
from .reroute_dashboard import render_reroute
from .domain import ValidationError
from .evaluation import Evaluator
from .io import canonical_json,scenario_hash,scenario_zip
from .planning import prepare_plan,move_rows
from .planning_search import optimize_plan
from .planning_artifacts import planning_zip,comparison_rows
from .visualization import layout_figure


def render_planning(scenario,selected):
    st.subheader('订单或通道变化后，怎样在有限搬迁下调整？')
    st.caption('修改值为每小时任务量/容量的绝对值。参考布局在新条件下会重新寻路，与“瓶颈与压力”的固定路径预测不同。搬迁按改变工位的设备台数计算，两台交换算两台。')
    mode=st.radio('搬迁参考布局',['输入初始布局','当前选中方案'],horizontal=True,key='plan_reference')
    reference=selected.genome if mode=='当前选中方案' else scenario.initial_genome()
    scope=hashlib.sha256((scenario_hash(scenario)+canonical_json(dict(order=reference.order,alpha_index=reference.alpha_index))).encode()).hexdigest()[:16]
    with st.expander('编辑物流需求 · 次/h',expanded=False):
        flows=st.data_editor(pd.DataFrame([dict(source=f.source,target=f.target,demand=f.demand) for f in scenario.flows],columns=['source','target','demand']),num_rows='dynamic',hide_index=True,width='stretch',key='plan_flows_'+scope,column_config={'source':st.column_config.TextColumn('起点设备 id',required=True),'target':st.column_config.TextColumn('终点设备 id',required=True),'demand':st.column_config.NumberColumn('任务量 / h',min_value=0.,max_value=1e9,required=True)})
        st.caption('可新增设备间需求。将现有任务量改为 0 可停用该任务；删除行也表示停用该任务。')
    with st.expander('编辑物理通道 · 容量与关闭',expanded=False):
        edges=st.data_editor(pd.DataFrame([dict(edge_id=e.id,capacity=e.capacity,open=True) for e in scenario.edges],columns=['edge_id','capacity','open']),hide_index=True,width='stretch',disabled=['edge_id'],key='plan_edges_'+scope,column_config={'edge_id':'通道 id','capacity':st.column_config.NumberColumn('容量 / h',min_value=.000001,max_value=1e9,required=True),'open':st.column_config.CheckboxColumn('保持通行',required=True)})
    mids=[m.id for m in scenario.machines]
    current=st.session_state.get('plan_locks',[])
    if any(m not in mids for m in current):
        st.session_state['plan_locks']=[m for m in current if m in mids]
    locks=st.multiselect('锁定在参考工位的设备',mids,key='plan_locks')
    left,right=st.columns(2)
    unlimited=left.checkbox('不限制搬迁台数',value=False,key='plan_unlimited')
    if st.session_state.get('plan_limit',0)>len(mids):
        st.session_state['plan_limit']=len(mids)
    limit=right.slider('最多搬迁设备台数',0,len(mids),min(2,len(mids)),key='plan_limit',disabled=unlimited)
    a,b,c=st.columns(3)
    algorithm=a.selectbox('重规划算法',['nsga2','ga','sa','greedy'],key='plan_algorithm')
    budget=b.select_slider('重规划评价预算',[100,250,500,1000],value=500,key='plan_budget')
    seed=c.number_input('重规划随机种子',0,2**32-1,42,1,key='plan_seed')
    try:
        original={(f.source,f.target):f.demand for f in scenario.flows}
        modified={}
        for row in flows.to_dict('records'):
            pair=(row['source'],row['target'])
            if pair in modified:
                raise ValidationError('同一物流需求不允许重复覆盖')
            modified[pair]=row['demand']
        changes=[dict(source=a,target=b,demand=q) for (a,b),q in modified.items() if (a,b) not in original or q!=original[(a,b)]]
        changes.extend(dict(source=a,target=b,demand=0) for a,b in original if (a,b) not in modified)
        original_caps={e.id:e.capacity for e in scenario.edges}
        closed=[r['edge_id'] for r in edges.to_dict('records') if not r['open']]
        capacities=[dict(edge_id=r['edge_id'],capacity=r['capacity']) for r in edges.to_dict('records') if r['open'] and r['capacity']!=original_caps[r['edge_id']]]
        request=dict(flows=changes,capacities=capacities,closed_edges=closed,locked_machines=locks,max_moves=None if unlimited else limit,reference_order=[scenario.machines[m].id for m in reference.order],reference_alpha=reference.alpha_index)
        problem=prepare_plan(scenario,request)
        token=hashlib.sha256((scenario_hash(scenario)+canonical_json(problem.request)+canonical_json(dict(algorithm=algorithm,budget=budget,seed=int(seed)))).encode()).hexdigest()
    except (ValidationError,TypeError,ValueError,KeyError) as exc:
        st.session_state.pop('planning_result',None)
        st.session_state.pop('plan_reroute_result', None)
        st.error(str(exc))
        st.info('请修正变更。无效输入不会生成或沿用旧的重规划方案。')
        return
    cached=st.session_state.get('planning_result')
    if cached is not None and cached['token']!=token:
        st.session_state.pop('planning_result',None)
        cached=None
    st.caption(f'待提交变更：{len(changes)} 项物流需求、{len(capacities)} 项容量、{len(closed)} 条关闭通道；锁定 {len(locks)} 台设备。')
    if st.button('执行受限重规划',type='primary',key='plan_run'):
        st.session_state.pop('planning_result',None)
        try:
            with st.spinner('验证硬约束并重新优化…'):
                result=optimize_plan(problem,algorithm,seed=int(seed),budget=int(budget))
                bundle=planning_zip(problem,result)
                cached=dict(token=token,result=result,bundle=bundle)
                st.session_state['planning_result']=cached
        except ValidationError as exc:
            st.error(str(exc))
            return
    if cached is None:
        st.session_state.pop('plan_reroute_result', None)
        st.info('编辑变更与约束后执行重规划。参数、参考布局或输入变化会使旧结果失效。')
        return
    result=cached['result']
    rows=comparison_rows(problem,result)
    labels={'reference_before':'参考布局 · 原条件','reference_after_rerouting':'参考布局 · 新条件重寻路','reoptimized':'受限重规划 · 新条件'}
    table=pd.DataFrame(rows)
    table['state']=table['state'].map(labels)
    table['max_utilization']=table['max_utilization'].map(lambda value:f'{value:.1%}')
    st.dataframe(table.rename(columns={'state':'对比状态','distance':'需求加权距离','pressure':'通道压力','max_utilization':'最大利用率','overloaded_edges':'超容量通道','moved_machines':'搬迁台数'}),hide_index=True,width='stretch')
    st.metric('实际搬迁设备台数',problem.constraints.moved(result.best.genome.order),delta=f"上限 {'不限制' if unlimited else limit}；锁定设备保持参考工位",delta_color='off')
    one,two=st.columns(2)
    with one:
        st.caption('参考布局在新条件下 · 已重新寻路')
        st.plotly_chart(layout_figure(problem.scenario,Evaluator(problem.scenario).evaluate(problem.reference_genome)),width='stretch',key='plan-reference-layout')
    with two:
        st.caption('受限重规划方案 · 相同新条件')
        st.plotly_chart(layout_figure(problem.scenario,result.best),width='stretch',key='plan-result-layout')
    moves=move_rows(problem,result.best.genome.order)
    if moves:
        st.dataframe(pd.DataFrame(moves).rename(columns={'machine_id':'设备','from_slot':'原工位','to_slot':'新工位'}),hide_index=True,width='stretch')
    else:
        st.info('当前代表方案无需搬迁设备；路由参数仍可能变化。')
    st.download_button('下载完整重规划包 ZIP',cached['bundle'],file_name='workshop-plan.zip',mime='application/zip',key='plan_download')
    st.download_button('下载变更后的场景 ZIP',scenario_zip(problem.scenario),file_name='changed-scenario.zip',mime='application/zip',key='plan_scenario_download')
    pick = st.radio('重路由使用的布局', ['参考布局（不搬迁）', '受限重规划布局'], horizontal=True, key='plan_reroute_layout')
    genome = problem.reference_genome if pick == '参考布局（不搬迁）' else result.best.genome
    render_reroute(problem.scenario, genome, prefix='plan_reroute')
    st.code('python -m workshop_opt verify-plan <解压后的规划目录>',language='powershell')
    st.caption('结果来自有限预算启发式搜索，不能证明全局最优；搬迁台数不等于搬迁费用，通道压力不等于实测排队时间。')


def render_paired_study(folder):
    raw = folder / 'paired.csv'
    meta = folder / 'study.json'
    if not (raw.exists() and meta.exists()):
        return
    study = json.loads(meta.read_bytes())
    if 'paired' not in study:
        return
    stats = study['paired']
    st.markdown('**不搬设备，改路能缓解多少超载？**')
    st.caption(f"{stats['pairs']} 组配对仿真 · 6 / 12 / 20 台设备 · 两种容量 · 每组最多 {study['reroute_budget']} 次寻路。"
               f"下图只展示原路由超载的 {stats['initially_overloaded']} 组，每个点代表一组前后对照。")
    a, b, c = st.columns(3)
    a.metric('总超额量变化中位数', f"{stats['median_excess_change_pct']:+.1f}%")
    b.metric('加权距离变化中位数', f"{stats['median_distance_change_pct']:+.1f}%")
    c.metric('改路后满足容量', f"{stats['repaired']} / {stats['initially_overloaded']}")
    frame = pd.read_csv(raw)
    frame = frame[frame.before_overloaded_edges > 0].copy()
    labels = {'capacity_met': '满足容量', 'proven_infeasible': '仅改路无法消除超载', 'undetermined': '尚未判定'}
    frame['容量结论'] = frame.feasibility.map(labels)
    frame['距离变化'] = (frame.after_distance / frame.before_distance - 1) * 100
    frame['超额量降幅'] = (1 - frame.after_excess_tasks / frame.before_excess_tasks) * 100
    frame['场景'] = frame.bottleneck.map({True: '瓶颈', False: '普通'})
    fig = px.scatter(frame, x='距离变化', y='超额量降幅', color='容量结论', symbol='容量结论',
                     hover_data=['seed', 'machines', '场景'], labels={'seed': '生成种子', 'machines': '设备数',
                     '距离变化': '需求加权距离变化（%）', '超额量降幅': '总超额量降幅（%）'},
                     color_discrete_map={'满足容量': '#087F8C', '仅改路无法消除超载': '#506F9E', '尚未判定': '#C57717'})
    fig.update_layout(height=440, legend=dict(orientation='h', y=1.04, yanchor='bottom', title_text=''),
                      margin=dict(t=65, b=50, l=75, r=25))
    st.plotly_chart(fig, width='stretch', key='reroute-paired-chart')
    st.caption(f"图割初筛证明 {stats['proven_infeasible']} 组仅改路无法消除超载，另有 {stats['undetermined']} 组需要联合复核。"
               f"{stats['longer_routes']} 组距离增加，{stats['more_overloaded_edges']} 组超载通道数增加。")
    st.download_button('下载全部配对结果 CSV', raw.read_bytes(), file_name='paired.csv', mime='text/csv')
    joint = folder.parent / 'joint' / 'summary.csv'
    if joint.exists():
        review = pd.read_csv(joint)
        proven = int((review.original_status == 'proven_infeasible').sum())
        st.markdown('**联合复核 · 每条通道至少要增加多少容量？**')
        st.caption(f'复核了 {len(review)} 组初筛未判定的场景，其中 {proven} 组原容量下无解。'
                   '设备不动，整项任务同时选路，所有通道增加同一整数容量，单位为次/h。')
        st.dataframe(review[['seed', 'local_excess', 'trials', 'infeasible_through', 'minimum']].rename(
            columns={'seed': '种子', 'local_excess': '局部改路后超额量', 'trials': '原容量分配尝试',
                     'infeasible_through': '仍无解的最大已测增量', 'minimum': '最小可行增量'}),
            hide_index=True, width='stretch')
        st.download_button('下载联合复核表', joint.read_bytes(), file_name='joint.csv', mime='text/csv')


def render_studies(root):
    root=Path(root)
    st.subheader('搬迁约束与需求扰动实验')
    routing = root / 'outputs/reroute/comparison.csv'
    if routing.exists():
        st.markdown('**相同订单变更下：改路线和搬设备分别能改善多少？**')
        frame = pd.read_csv(routing)
        frame['strategy'] = frame['strategy'].map({
            'fixed_original_routes': '不搬 · 原路由', 'fixed_rerouted': '不搬 · 改路',
            'relocated_original_routes': '受限搬迁 · 原路由', 'relocated_rerouted': '受限搬迁 · 再改路',
        })
        frame['max_utilization'] = frame['max_utilization'].map(lambda u: f'{u:.1%}')
        st.dataframe(frame.drop(columns=['status']).rename(columns={
            'strategy': '方案', 'moved_machines': '搬迁台数', 'distance': '需求加权距离',
            'pressure': '通道压力', 'max_utilization': '最大利用率', 'overloaded_edges': '超载通道数',
            'excess_tasks': '总超额任务量（次/h）', 'changed_routes': '改路任务数', 'attempts': '重路由尝试次数',
        }), hide_index=True, width='stretch')
        st.caption('12 台设备仿真，M07→M08 任务量翻倍，锁定 M01。搬迁沿用已保存的 2 台上限方案；两个布局的改路预算均为 100 次。')
        st.download_button('下载搬迁／改路对照 CSV', routing.read_bytes(), file_name='reroute-comparison.csv', mime='text/csv')
    render_paired_study(routing.parent)
    relocation=root/'outputs/relocation'
    robustness=root/'outputs/robustness'
    if (relocation/'comparison.csv').exists():
        st.markdown('**同一订单变化下的搬迁上限对比**')
        frame=pd.read_csv(relocation/'comparison.csv')
        display=frame.copy()
        display['max_utilization']=display['max_utilization'].map(lambda value:f'{value:.1%}')
        st.dataframe(display.rename(columns={'limit':'最多搬迁台数','solver_seed':'搜索种子','budget':'评价预算','evaluations':'实际评价数','moved_machines':'实际搬迁台数','distance':'需求加权距离','pressure':'通道压力','max_utilization':'最大利用率','score':'综合目标'}),hide_index=True,width='stretch')
        plotted=frame.copy()
        plotted['limit']=plotted['limit'].astype(str)
        plotted['solver_seed']=plotted['solver_seed'].astype(str)
        figure=px.line(plotted,x='limit',y='score',color='solver_seed',markers=True,category_orders={'limit':['0','2','4','unlimited']},labels={'limit':'最多搬迁设备台数','score':'归一化综合目标 ↓','solver_seed':'搜索种子'},color_discrete_sequence=['#087F8C','#B78740','#667EA0'])
        figure.update_xaxes(type='category',categoryorder='array',categoryarray=['0','2','4','unlimited'])
        figure.update_layout(height=340)
        st.plotly_chart(figure,width='stretch',key='relocation-study-chart')
        st.caption('锁定 M01；同一需求变化、种子和评价预算。上限计设备台数；启发式搜索结果不保证随上限单调改善。')
        st.download_button('下载搬迁阶梯结果 CSV',(relocation/'comparison.csv').read_bytes(),file_name='relocation.csv',mime='text/csv')
    else:
        st.info('搬迁阶梯实验尚未生成。可使用 CLI tradeoff 命令运行。')
    if (robustness/'summary.csv').exists() and (robustness/'validation.json').exists():
        st.markdown('**新生成实例与配对需求扰动**')
        proof=json.loads((robustness/'validation.json').read_text(encoding='utf-8'))
        st.caption(f"已有 {proof['nominal_runs']} 个名义运行、{proof['perturbation_evaluations']} 次扰动评价。数据为仿真，需使用 verify-robustness 独立核验。")
        summary=pd.read_csv(robustness/'summary.csv')
        a,b=st.columns(2)
        size=a.selectbox('扰动实验设备规模',sorted(summary['size'].unique().tolist()),key='study_size')
        bottleneck=b.selectbox('扰动实验容量场景',[True,False],format_func=lambda value:'瓶颈容量' if value else '普通容量',key='study_bottleneck')
        display=summary[(summary['size']==size)&(summary['bottleneck']==bottleneck)].copy()
        for name in ('mean_max_utilization','over_capacity_fraction'):
            display[name]=display[name].map(lambda value:f'{value:.1%}')
        st.dataframe(display.rename(columns={'size':'设备数','bottleneck':'瓶颈容量','algorithm':'算法','nominal_runs':'名义运行数','perturbation_rows':'扰动评价数','mean_score':'综合目标均值','p90_score':'综合目标90%分位','mean_max_utilization':'最大利用率均值','over_capacity_fraction':'超容量样本比例'}),hide_index=True,width='stretch')
        samples=pd.read_csv(robustness/'perturbations.csv')
        samples=samples[(samples['size']==size)&(samples['bottleneck']==bottleneck)]
        figure=px.box(samples,x='algorithm',y='score',color='algorithm',points=False,labels={'algorithm':'方法','score':'扰动条件下归一化综合目标 ↓'},category_orders={'algorithm':['baseline','greedy','sa','ga','nsga2']},color_discrete_sequence=['#B6C1CE','#D1B585','#819AB0','#3A9D94','#087F8C'])
        figure.update_layout(height=360,showlegend=False)
        st.plotly_chart(figure,width='stretch',key='robustness-study-chart')
        st.download_button('下载需求扰动完整结果 CSV',(robustness/'perturbations.csv').read_bytes(),file_name='robustness.csv',mime='text/csv')
        st.caption('每项需求独立作 ±20% 均匀扰动；同一实例/样本在方法间配对。保持布局及 alpha，重新寻路，不重新优化。均值、90%分位和超容量比例为描述统计；重复运行和扰动不是独立样本。')
    else:
        st.info('鲁棒性实验尚未生成。可使用 CLI robustness 命令运行。')
