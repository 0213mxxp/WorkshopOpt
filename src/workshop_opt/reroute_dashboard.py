"""Compare before/after routes without altering the selected layout or run."""
import pandas as pd
import streamlit as st

from .artifacts import _json
from .domain import ValidationError
from .joint_routing import capacity_threshold
from .io import scenario_hash
from .reroute import OVERLOAD_LIMIT, reroute
from .reroute_artifacts import _bundle, metric_row
from .visualization import layout_figure

STATUS = {
    'capacity_met': '已找到满足容量的方案。',
    'budget_exhausted': '预算用尽，尚未找到满足容量的方案。',
    'no_local_improvement': '未发现可接受的单任务改派，尚未找到满足容量的方案。',
}


def _boundary(cut):
    if cut.partition == 'node':
        return f'接入点 {cut.boundary}'
    return f'{cut.partition} ≤ {cut.boundary:g} m'


def render_bound(report):
    bound = report.bound
    if report.feasibility == 'capacity_met':
        st.success(STATUS[report.status])
    elif report.feasibility == 'proven_infeasible':
        st.warning('固定布局下，仅改路无法消除超载。保持当前任务和容量时，至少一条通道必然超载。')
    else:
        st.warning(STATUS[report.status] + ' 已检查的分界也不足以证明无解。')
    before, after = report.baseline, report.best
    a, b, c = st.columns(3)
    a.metric('总超额量 · 次/h', f'{after.excess_tasks:g}', f'{after.excess_tasks-before.excess_tasks:+g}', delta_color='inverse')
    b.metric('总超额量下界 · 次/h', f'{bound.excess_floor:g}')
    c.metric('需求加权距离 · task·m/h', f'{after.distance:,.1f}', f'{after.distance-before.distance:+g}', delta_color='inverse')
    if bound.excess_floor > 0 and after.excess_tasks == bound.excess_floor:
        st.info('已达到总超额量下界。结论仅限该布局的这一项指标，距离和峰值利用率仍可能改善。')
    peak = bound.peak_witness
    if peak and report.best.overloaded_edges:
        st.text(f'峰值利用率下界 {bound.peak_floor:.2%}  ·  {_boundary(peak)}  ·  '
                f'跨界需求 / 总容量 = {peak.demand:g} / {peak.capacity:g}，'
                f'最大整项需求 / 最大单通道容量 = {peak.largest_task:g} / {peak.largest_edge:g}')
        if bound.disjoint_witnesses:
            st.caption('下表各组通道互不重叠，可累加超额量下界。每组同时检查总容量和整项任务的通行限制。')
            st.dataframe(pd.DataFrame([dict(分界=_boundary(cut), 跨界需求=cut.demand,
                         总容量=cut.capacity, 超额量下界=cut.excess_floor, 跨界通道=' · '.join(cut.edges))
                         for cut in bound.disjoint_witnesses]), hide_index=True, width='stretch')


def render_joint(scenario, genome, token, prefix):
    st.markdown('**联合寻路与统一扩容**')
    st.caption('固定布局，允许所有任务同时改路。对每条通道统一增加 0～16 次/h，仅求最小可行整数增量。')
    key = prefix + '_joint'
    if st.button('复核最小统一增量', key=key + '_run'):
        with st.spinner('枚举可用路径并复核相邻容量…'):
            st.session_state[key] = (token, capacity_threshold(scenario, genome))
    saved = st.session_state.get(key)
    if saved is None or saved[0] != token:
        return
    result = saved[1]
    if result['minimum'] is not None:
        st.success(f"每条通道最少增加 {result['minimum']} 次/h 即可满足容量。")
    elif result['reason'] == 'above_limit':
        st.warning('每条通道增加 16 次/h 仍无法满足容量。更大增量未测试。')
    else:
        reasons = {'non_integral': '需求或容量含小数', 'path_limit': '单项任务路径数超过 512',
                   'budget_exhausted': '搜索预算耗尽', 'capacity_limit': '扩容后超出容量范围',
                   'size_limit': '超过 32 个节点、64 条通道或 16 项正需求的限制'}
        st.warning(f"未确定最小增量。{reasons[result['reason']]}。")
    labels = {'capacity_met': '找到路线', 'proven_infeasible': '无可行路线', 'undetermined': '未判定'}
    st.dataframe(pd.DataFrame([dict(统一增量=p['increment'], 结论=labels[p['status']],
                  路径前缀数=p['path_steps'], 分配尝试=p['trials']) for p in result['probes']]),
                 hide_index=True, width='stretch')
    if result['solution']:
        st.caption(f"以下路线对应每条通道增加 {result['feasible_at']} 次/h。")
        st.dataframe(pd.DataFrame([dict(起点=r['source'], 终点=r['target'], 需求=r['demand'],
                      经过通道=' → '.join(r['edges'])) for r in result['solution']['routes']]),
                     hide_index=True, width='stretch')
    st.download_button('下载联合复核 JSON', _json(dict(scenario=scenario.as_dict(), **result)),
                       file_name='joint-routing.json', mime='application/json', key=key + '_download')


def render_reroute(scenario, genome, *, prefix):
    with st.expander('固定布局 · 容量感知重路由'):
        st.caption('只改派整项运输任务，不搬设备、不分流。优先减少超载，距离可能增加；未找到满足容量的方案不等于无解。')
        budget = st.select_slider('寻路尝试上限', [10, 25, 50, 100, 200, 500], value=100, key=prefix + '_budget')
        key = prefix + '_result'
        token = (scenario_hash(scenario), genome, budget)
        saved = st.session_state.get(key)
        if saved is not None and saved[0] != token:
            st.session_state.pop(key, None)
            saved = None
        if st.button('执行固定布局重路由', key=prefix + '_run'):
            try:
                with st.spinner('尝试重新分配超载通道上的运输任务…'):
                    report = reroute(scenario, genome, budget=budget)
                    saved = (token, report, _bundle(scenario, report))
                    st.session_state[key] = saved
            except ValidationError as exc:
                st.session_state.pop(key, None)
                st.error(str(exc))
                return
        if saved is None:
            return
        _, report, bundle = saved
        render_bound(report)
        table = pd.DataFrame([metric_row('原路由', report.baseline), metric_row('局部重路由', report.best)])
        table['max_utilization'] = table['max_utilization'].map(lambda u: f'{u:.1%}')
        st.dataframe(table.rename(columns={'strategy': '方案', 'distance': '需求加权距离', 'pressure': '通道压力',
                     'max_utilization': '最大利用率', 'overloaded_edges': '超载通道数',
                     'excess_tasks': '总超额任务量（次/h）'}), hide_index=True, width='stretch')
        reason = {'capacity_met': '已满足容量', 'budget_exhausted': '已用完预算',
                  'no_local_improvement': '未找到更优的单项改派'}[report.status]
        st.caption(f'寻路 {report.attempts}/{report.budget} 次，{reason}。接受 {report.accepted} 次改派，最终有 {len(report.changed_routes)} 项任务路径不同。')
        remaining = [dict(通道=edge.id, 负载=load, 容量=edge.capacity, 利用率=f'{load/edge.capacity:.1%}')
                     for edge, load in zip(scenario.edges, report.best.edge_loads)
                     if load/edge.capacity > OVERLOAD_LIMIT]
        if remaining:
            st.markdown('**剩余超载通道**')
            st.dataframe(pd.DataFrame(remaining), hide_index=True, width='stretch')
        if report.changed_routes:
            st.dataframe(pd.DataFrame([dict(起点=old.source, 终点=old.target, 每小时任务量=old.demand,
                原通道=' → '.join(old.edges), 新通道=' → '.join(new.edges))
                for old, new in report.changed_routes]), hide_index=True, width='stretch')
            st.plotly_chart(layout_figure(scenario, report.best), width='stretch', key=prefix + '_chart')
        st.download_button('下载可复算重路由 ZIP', bundle, file_name='workshop-reroute.zip',
                           mime='application/zip', key=prefix + '_download')
        if remaining and len(scenario.nodes) <= 32 and len(scenario.edges) <= 64 and len(report.best.routes) <= 16:
            render_joint(scenario, genome, token, prefix)
