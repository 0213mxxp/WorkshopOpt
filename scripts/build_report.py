"""Write a Chinese evidence-led report from actual saved outputs."""
from pathlib import Path
import json
import pandas as pd
from workshop_opt.domain import Genome, ALPHAS
from workshop_opt.scenarios import generate_scenario
from workshop_opt.evaluation import Evaluator
from workshop_opt.io import scenario_hash
from workshop_opt.artifacts import engine_hash

ROOT = Path(__file__).resolve().parents[1]


def main():
    b = pd.read_csv(ROOT/"outputs/benchmark/raw.csv")
    a = pd.read_csv(ROOT/"outputs/ablation/raw.csv")
    s = pd.read_csv(ROOT/"outputs/sensitivity/raw.csv")
    scenario = generate_scenario(12,True,42)
    evaluator = Evaluator(scenario)
    fixed = []
    for k,alpha in enumerate(ALPHAS):
        ev = evaluator.evaluate(Genome(scenario.initial_genome().order,k))
        fixed.append(dict(alpha=alpha,distance=ev.distance,pressure=ev.pressure,max_utilization=ev.max_utilization))
    pd.DataFrame(fixed).to_csv(ROOT/"outputs/ablation/fixed-layout-routing.csv",index=False,encoding="utf-8-sig")
    lines = ["# 实验结果与结论边界","", "所有结果均来自本项目实际运行。数据为仿真，不代表真实工厂部署收益。","", "## 实验设置","", "- 仿真生成种子 42；设备数 6/12/20，每种规模含普通与瓶颈容量。", "- SA、GA、NSGA-II：每场景种子 0～9，共 180 次随机搜索，每次预算 1000，种群默认 40，变异率 0.15，w=0.5。", "- 初始与贪心：每场景各一次确定性参考，计 12 次。基准部分共 192 次。", "- 参数敏感性：12 台设备瓶颈场景，GA/NSGA-II，种群 20/40/80，变异率 0.05/0.15/0.30，每组合 5 个种子，共 90 次。", "- 联合路由消融：NSGA-II，12 台设备瓶颈场景，种子 0～9；完整方案与固定 alpha=0 各 10 次，共 20 次。另对固定初始布局枚举五个 alpha。", "- 批次共 302 次运行；演示运行和小规模精确枚举另行保存。运行耗时在多进程环境测得，不能据此做严格的算法速度排名。", "", "## 综合比较","", "下表按同一算法的六场景、每场景十个种子等权汇总。改善百分比先相对于各场景初始方案计算，再取均值；不是把不同规模原始距离混在一起求比例。综合目标越低越好。", "", "| 算法 | 综合目标均值 | 物流距离改善均值 | 通道压力改善均值 |", "| --- | ---: | ---: | ---: |"]
    for algorithm in ("sa","ga","nsga2"):
        values = b[b.algorithm==algorithm]
        display = "NSGA-II" if algorithm=="nsga2" else algorithm.upper()
        lines.append(f"| {display} | {values.score.mean():.4f} | {values.distance_gain_pct.mean():.2f}% | {values.pressure_gain_pct.mean():.2f}% |")
    lines += ["", "当前默认加权目标下 SA 的跨场景平均综合目标更低。NSGA-II 的主要输出是已发现的非支配方案集；不能把输出方案更多直接解释为综合目标更优。六台设备实例上多个方法的综合目标接近，不能据此声称大规模结果已达全局最优。", "", "原始值见 outputs/benchmark/raw.csv；各场景、算法的均值、样本标准差和样本数见 summary.csv。所有随机搜索均包含初始方案锚点。", "", "## 12 台设备瓶颈场景","", "| 算法 | 综合目标均值 ± 样本标准差 | 物流距离改善均值 | 压力改善均值 |", "| --- | ---: | ---: | ---: |"]
    for algorithm in ("baseline","greedy","sa","ga","nsga2"):
        v = b[(b.scenario=="synthetic-12-bottleneck")&(b.algorithm==algorithm)]
        label = "NSGA-II" if algorithm=="nsga2" else algorithm.upper()
        spread = f"{v.score.std(ddof=1):.4f}" if len(v)>1 else "不适用（确定性单次）"
        lines.append(f"| {label} | {v.score.mean():.4f} ± {spread} | {v.distance_gain_pct.mean():.2f}% | {v.pressure_gain_pct.mean():.2f}% |")
    joint = a[a.fixed_alpha.astype(str)=="joint"].score
    layout = a[a.fixed_alpha.astype(str)=="0"].score
    lines += ["", "## 路由消融", "", f"联合布局与路由：综合目标 {joint.mean():.4f} ± {joint.std(ddof=1):.4f}；固定 alpha=0 的仅布局方案：{layout.mean():.4f} ± {layout.std(ddof=1):.4f}。这里是十个配对种子的描述性结果，未作显著性检验；部分种子的联合方案可能更差。", "", "固定初始布局、只改变路由参数的结果保存在 outputs/ablation/fixed-layout-routing.csv；它与外层随机布局优化分开比较。", "", "## 参数敏感性", "", "以下仅报告本场景、本预算的最低均值组合，避免称为普遍最优超参数。", ""]
    for algorithm in ("ga","nsga2"):
        grouped = s[s.algorithm==algorithm].groupby(["population","mutation_rate"]).score.mean()
        pop,mutation = grouped.idxmin()
        label = "NSGA-II" if algorithm=="nsga2" else algorithm.upper()
        lines.append(f"- {label}：种群 {pop}、变异率 {mutation:g}，五种子综合目标均值 {grouped.min():.4f}。")
    lines += ["", "## 多目标质量与精确参考", "", "Hypervolume 使用各场景共同的固定归一化尺度与参考点，记录在 hypervolume_reference.json。参考点根据本批所有输出统一设定；不同场景或不同实验批次的 hypervolume 不直接横向比较。", "", "六设备精确参考枚举尺寸可行排列与五个 alpha，仅证明固定路由规则下的有限决策空间结果。已保存的参考文件位于 outputs/exact；不证明连续设备布局或任意路由的全局最优。", "", "## 图表索引", "", "- outputs/benchmark/figures/algorithm-comparison：六场景算法比较，柱为均值、误差为样本标准差；基准/贪心没有种子方差。", "- outputs/benchmark/figures/convergence：种子 0 的单次轨迹，不能把这条曲线当成十种子平均。", "- outputs/benchmark/figures/pareto-example：明确配置下的已发现非支配方案；连线仅作视觉引导。", "- outputs/benchmark/figures/layout-before 与 layout-after：相同颜色尺度下的通道负载。", "- outputs/sensitivity/figures：五种子均值热图，方差保留在数据表。", "- outputs/ablation/figures/routing-ablation：十个配对种子的散点与箱线。", "", "每幅图提供 PNG 预览、SVG、PDF 和独立图注；数量和路径均可追溯至实际 CSV 和运行记录。", "", "## 局限", "", "仿真需求和容量未用真实工厂校准；稳态压力不能替代排队或车辆仿真。仅六个固定实例，生成种子的变化、需求扰动与更大规模尚待验证。alpha 的离散集合及固定需求分配顺序限制了解空间。当前没有可靠的实际部署性能结论。", "", f"本报告对应计算引擎 SHA-256：{engine_hash()}。", "", f"固定布局路由场景 SHA-256：{scenario_hash(scenario)}。", ""]
    (ROOT/"docs/experiments.md").write_text("\n".join(lines),encoding="utf-8")
    print("Updated evidence-led experiment report and fixed-layout routing data.")


if __name__ == "__main__":
    main()
