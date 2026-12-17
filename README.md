# WorkshopOpt · 车间布局与物流路径优化

[**在线交互演示**](https://0213mxxp.github.io/WorkshopOpt/) · [下载 v0.5.0](https://github.com/0213mxxp/WorkshopOpt/releases/tag/v0.5.0) · [联合搜索与扩容](docs/release-0.5.0.md) · [图割下界](docs/release-0.4.0.md) · [验收记录](docs/validation.md)

[![Python checks](https://github.com/0213mxxp/WorkshopOpt/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/0213mxxp/WorkshopOpt/actions/workflows/ci.yml)

WorkshopOpt compares facility layouts and routing strategies on synthetic workshop networks. [Run the demo](https://0213mxxp.github.io/WorkshopOpt/) or follow the [development guide](CONTRIBUTING.md) to reproduce the results.

**订单增加后，改路线能解决多少问题？** 在 180 组配对仿真中，117 组原先超载。保持设备不动，逐组比较改路前后，总超额量降幅中位数为 **42.9%**，需求加权距离增幅中位数为 **10.8%**。27 组满足容量。其余 90 组在原容量下无可行路线，图割下界判定了 87 组，联合搜索判定了最后 3 组。

**每条通道增加多少容量才够？** 对最后 3 组 6 台设备的仿真，保持布局与订单不变，假设所有通道增加同一整数容量。最小可行增量分别为每条通道每小时 **5、7、11 次**。[复核记录](outputs/joint/summary.csv) 单独保存，扩容效果不计入上述改路指标。

**一分钟体验**　打开在线演示，切换方案 01 和 02，观察固定布局下改路如何把总超额量从 156 降到 90 次/h。再选择种子 1008，把每条通道的扩容量从 6 调到 7，查看满足容量的路线。

离线体验可下载 [WorkshopOpt.html](https://github.com/0213mxxp/WorkshopOpt/releases/download/v0.5.0/WorkshopOpt.html) 并双击打开。在线和离线演示展示已保存的仿真结果。导入数据、运行优化算法和导出新方案需要启动本地工作台。

![四方案交互演示](outputs/ui/15-showcase.png)

## 能做什么

- 在带尺寸约束的固定候选工位间分配设备。
- 在带共享容量的通道图上分配真实可通行路径。
- 同时评价需求加权物流距离和通道负载压力，比较贪心、SA、GA、NSGA-II。
- 查看前后布局、通道热度、单条物流路径、非支配档案和收敛历史。
- 解释具体通道负载来自哪些运输任务，逐项核对双向共享容量。
- 在固定布局和路径下调整需求/容量倍率，查看压力网格、容量阈值，并导出可复算分析包。
- 导出输入、指标、布局、路径、种子、评价历史、软件版本与哈希；通过独立命令重新计算校验。
- 修改个别物流需求、物理通道容量或关闭通道，在锁定设备和搬迁上限下重新优化，并核验全部搜索历史。
- 比较不同搬迁上限，以及新增实例和配对需求扰动下的表现。
- 固定布局下改派超载通道上的整项任务，计算峰值利用率与总超额量下界，区分搜索停止和可行性结论。
- 内置六个场景与实际运行的算法、参数敏感性和消融结果。

## Windows 启动

可双击根目录的“启动项目.bat”。更新代码或解压新版后，先停止旧服务再启动；已有进程可能仍缓存旧模块。若 8501 已被占用，启动脚本会明确报错，不会让你误以为新版已启动。也可执行 .\scripts\start.ps1 -Port 8502，然后打开新端口地址。

在已安装依赖的项目目录打开 PowerShell，执行下列命令。

~~~powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
~~~

浏览器打开 http://127.0.0.1:8501 。或者执行 .\scripts\start.ps1，脚本会在环境缺失时创建并安装依赖。

在另一台机器首次安装：

~~~powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
~~~

需要 Python 3.11+。无需数据库、竞赛服务或账号。依赖安装需要网络，安装完成后运行本地场景不需要联网。requirements-tested.txt 记录本次实际使用的直接依赖版本；它不是完整的跨平台锁文件。

## 两分钟操作

1. 保持 12 台设备、瓶颈容量、NSGA-II、种子 42、500 次评价。
2. 点击“运行优化”，查看初始与优化布局、物流距离与通道压力。
3. 在“查看优化方案”中切换 Pareto 方案；高亮一个物流任务查看实际通道路径。
4. 打开“瓶颈与压力”，选择通道和贡献任务，调整需求/容量倍率；倍率分析保持路径不变。展开“固定布局 · 容量感知重路由”并执行，查看改派路径和下界。
5. 在“稳健性实验”查看四方案对照和改路散点图。在“实验报告”查看不同算法与多个种子的结果。
6. 打开“导出与复现”，下载完整运行包；其中 best/layout.csv 对应综合代表方案，当前选中方案可另存 JSON。

屏幕上的运行时间依赖机器。不要把通道压力下降百分比写成实际车辆等待时间或产能提高百分比。

## 命令行运行与验证

~~~powershell
.\.venv\Scripts\python.exe -m workshop_opt generate --out data/scenarios
.\.venv\Scripts\python.exe -m workshop_opt run --input data/scenarios/synthetic-12-bottleneck.zip --algorithm nsga2 --seed 42 --budget 500 --out outputs/my-run
.\.venv\Scripts\python.exe -m workshop_opt verify outputs/my-run
.\.venv\Scripts\python.exe -m workshop_opt exact --input data/scenarios/synthetic-6-bottleneck.zip --out outputs/my-exact.json
~~~

run 拒绝覆盖非空目录；重跑时使用新的输出目录。verify 会检查文件清单、输入哈希、搜索配置、归一化尺度、保存方案、评价历史与各导出文件是否一致，并单独报告引擎版本是否匹配。它不提供数据来源的数字签名认证。软件版本变化可能带来不同的随机搜索轨迹，应保留原始版本与配置。

## 诊断瓶颈与压力分析

~~~powershell
.\.venv\Scripts\python.exe -m workshop_opt analyze outputs/demo --solution best --demand-factor 1.5 --capacity-factor 2 --out outputs/my-analysis
.\.venv\Scripts\python.exe -m workshop_opt verify-analysis outputs/my-analysis
.\.venv\Scripts\python.exe scripts/plot_analysis.py outputs/my-analysis
~~~

也可用 --solution baseline 或 --solution pareto:1 分析不同的已保存方案。输出包含输入 ZIP、所选方案、通道明细、贡献任务和倍率网格。倍率接口接受有限需求因子 a≥0、有限容量因子 b>0；界面滑块只是常用范围。无法表示的计算结果明确报错，辅助网格中的此类点标记为不可表示。

数学阈值只针对固定的当前路径和任务构成，不是工厂等待时间预测，也不是全局最小扩容投资结论。详见 [瓶颈与压力分析](docs/explainability.md)。

## 场景变更、设备锁定与最多搬迁

在“场景重规划”编辑任务量和通道，选择搬迁参考布局、锁定设备及最多搬迁台数，执行后下载完整规划包。修改请求会使旧结果失效。

~~~powershell
.\.venv\Scripts\python.exe -m workshop_opt plan --input data/scenarios/synthetic-12-bottleneck.zip --changes configs/replanning-demo.json --algorithm nsga2 --seed 7 --budget 500 --out outputs/my-plan
.\.venv\Scripts\python.exe -m workshop_opt verify-plan outputs/my-plan
.\.venv\Scripts\python.exe -m workshop_opt robustness --config configs/robustness.json --out outputs/my-robustness --workers 4
.\.venv\Scripts\python.exe -m workshop_opt verify-robustness outputs/my-robustness
.\.venv\Scripts\python.exe -m workshop_opt tradeoff --config configs/relocation.json --out outputs/my-relocation
.\.venv\Scripts\python.exe -m workshop_opt verify-tradeoff outputs/my-relocation
~~~

两台设备交换算搬迁两台。重规划会重新寻路，区别于固定路径压力分析；容量压力是软目标，结果可能仍有超容量通道。当前新增96个名义运行、1920次配对需求扰动和12个搬迁规划，详见 [重规划说明](docs/replanning.md) 与 [稳健性实验](docs/robustness.md)。

## 复现实验

~~~powershell
.\.venv\Scripts\python.exe -m workshop_opt experiment --config configs/benchmark.json --out outputs/benchmark-reproduced --workers 4
.\.venv\Scripts\python.exe -m workshop_opt experiment --config configs/sensitivity.json --out outputs/sensitivity-reproduced --workers 4
.\.venv\Scripts\python.exe -m workshop_opt experiment --config configs/ablation.json --out outputs/ablation-reproduced --workers 4
.\.venv\Scripts\python.exe -m workshop_opt report outputs/benchmark-reproduced
~~~

基准 192 次（含 12 次确定性参考）、敏感性 90 次、消融 20 次，共 302 次。随机搜索均用相同 1000 次评价预算，基准每种搜索算法每场景十个种子。已完成结果与分析见 [实验报告](docs/experiments.md)。

同一实验目录支持验证后复用已完成运行；配置、输入生成种子或引擎变化时拒绝混用。每个运行必须对应配置声明的任务，额外目录也会被拒绝进入统计。

完整运行目录在本地 outputs/*/runs 中；交付包和 Git 中用 runs.zip 保存同一批完整记录。report、断点续跑和整包验证会自动恢复缺失记录，也可显式执行：

~~~powershell
.\.venv\Scripts\python.exe -m workshop_opt restore outputs/benchmark
.\.venv\Scripts\python.exe scripts/validate_delivery.py
~~~

恢复会校验实际解压大小、文件清单、哈希和方案指标；遇到已有但不同的记录会停止，不覆盖它。重新打包时，如果只有 runs.zip，会保留有效归档，避免产生空包。完整验证还会核对 raw.csv、summary.csv 和 hypervolume 参考点。

## 模型边界

本版做固定候选工位的设备分配，不做任意连续位置摆放或旋转。路径分配是带压力代价的确定性 Dijkstra 启发式，不是全局最优多商品流。拥堵指标是稳态容量压力，不含真实排队、时间窗、多车避碰或加工排程。

6 台设备的小规模枚举参考只覆盖固定路由规则和五个 alpha。NSGA-II 返回的是已发现的非支配档案，不是对全局前沿的证明。

## 目录

~~~text
app.py                       中文界面入口
src/workshop_opt/            独立模型、路由、算法与实验包
data/scenarios/              六套仿真输入 ZIP
configs/                     基准、敏感性与消融配置
tests/                       正确性、复现、导出与界面测试
scripts/                     启动、报告、浏览器 QA 与交付工具
outputs/demo/                可直接验证的一次演示结果
outputs/benchmark/           基准原始表、汇总、图表与完整记录
outputs/sensitivity/         参数敏感性结果
outputs/ablation/             路由消融与固定布局路由比较
outputs/exact/                小规模精确参考
outputs/analysis/             可独立验证的瓶颈/压力分析与图表
outputs/performance/          同一评价输出下的缓存测量
outputs/reroute/              四方案对照、180 组配对记录和重放包
outputs/joint/                三组联合搜索记录与最小统一扩容量
outputs/ui/                   实际界面截图、验收记录与重规划录像
docs/                         技术文档与复试材料
~~~

## 阅读与展示材料

- [数学模型](docs/model.md)、[算法设计](docs/algorithms.md)、[系统架构](docs/architecture.md)、[瓶颈与压力分析](docs/explainability.md)
- [数据格式](docs/data-format.md)、[实验结果](docs/experiments.md)、[验收记录](docs/validation.md)、[0.1.1 检查与修复](docs/hardening-0.1.1.md)
- [3～5 分钟演示讲稿](docs/demo-script.md)、[简历与掌握清单](docs/resume.md)
- [开发与贡献指南](CONTRIBUTING.md) · [工作台操作录像](outputs/ui/demo.mp4)
- [重规划无声录像](outputs/ui/replanning-demo.mp4) · [配对散点图](outputs/ui/14-paired.png) · [网页重路由](outputs/ui/13-reroute.png)

## 验证

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m workshop_opt verify outputs/demo
~~~

缓存测量可执行 scripts/profile_evaluator.py。它在独立子进程评估同一组候选，核对完整评价 SHA-256，并记录 Python 追踪分配；不把单次运行时间当作算法速度排名。精确枚举不再缓存全部候选评价，仍保存必要的非支配档案。

可选真实浏览器验收：安装 playwright==1.55.0 并运行 python -m playwright install chromium，再执行 scripts/browser_qa.py；测试访问已经启动的本地 8501 服务，保存截图和无声录像。日常运行系统不需要 Playwright。

代码与文档采用 AI 辅助开发。用于复试或简历前，应能手算目标、解释算法并独立完成至少一次修改和复现；只填写真实理解与完成的个人贡献。
