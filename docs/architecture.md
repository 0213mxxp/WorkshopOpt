# 系统架构

算法包为核心；命令行和 Streamlit 界面共享同一组函数。页面不重复计算目标函数。

~~~mermaid
flowchart TD
    A[内置仿真 / ZIP 导入] --> B[IO + 物理约束校验]
    B --> C[Scenario / Genome]
    C --> D[Dijkstra 路由分配]
    D --> E[统一目标评价]
    E --> F[贪心 / SA / GA / NSGA-II]
    F --> G[代表方案 / 非支配档案 / 历史]
    G --> H[中文交互工作台]
    G --> I[结果包与独立复算]
    F --> J[批次实验 / 参数敏感性 / 消融]
    J --> K[原始 CSV / 图表 / 实验报告]
~~~

| 模块 | 职责 |
| --- | --- |
| analysis.py / analysis_artifacts.py | 通道贡献、固定路径缩放、阈值与分析包复算 |
| analysis_dashboard.py | 结果解释与压力网格界面，复用分析模块 |
| domain.py | 实体、单位、几何与尺寸可行性 |
| io.py | ZIP/JSON 导入导出、规范化与输入哈希 |
| scenarios.py | 明确标注的可重复仿真数据生成 |
| routing.py | 稳定寻路、物理边长度、双向共享负载 |
| evaluation.py | 唯一的目标函数与路径评价 |
| algorithms/ | 可行排列操作、预算、搜索、非支配和精确枚举 |
| artifacts.py / result_validation.py | 标准导出、文件哈希、方案与历史语义交叉校验 |
| zip_utils.py / run_archive.py | 实际解压限额、完整运行归档与不覆盖恢复 |
| experiments.py | 实验矩阵、进程并行、断点复用与汇总 |
| visualization.py / plots.py | 交互图与基于保存数据的静态图 |
| dashboard.py / cli.py | 用户交互入口 |

界面选择新场景时按输入哈希清除历史结果。导入错误直接显示校验消息，不继续展示旧场景指标。批次实验的配置或计算引擎变化时拒绝在同一目录混合新旧运行。

0.1.1 的交付验证会从 runs.zip 恢复缺失记录，核对任务集合和导出表。只有当新 ZIP 完整写入并通过检查后才替换旧包。

## 场景重规划与稳健性

planning.py负责规范变更、参考分配与硬约束；planning_search.py以Context扩展候选生成，复用原评价和迭代；planning_artifacts.py负责变更重建、全部历史及派生表复算。planning_dashboard.py提供两个页面，共享这些入口。

planning_experiments.py组织搬迁阶梯；robustness.py复用原实验矩阵并补充配对需求扰动和描述性汇总。旧引擎、规划源码、扰动源码分开指纹，避免将同一目标模型与不同搜索/试验过程混为一谈。原303个记录仍由原引擎复核，新增试验另存配置与归档。
