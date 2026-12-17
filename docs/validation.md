# 实际验收记录 · 0.5.0

2026 年 12 月 17 日。项目环境通过 203 项测试。另用独立 Python 环境关闭用户目录依赖后完成整包复算，详见 [验证结果](../outputs/validation.json)。

GitHub Actions workflow `.github/workflows/ci.yml` repeats the test suite and saved-study verification on pushes, pull requests, and manual runs.

- 对 243 组小图枚举全部不同方向的直达或绕行选择，核对联合搜索得到的最小统一增量。
- 对三个 6 台设备案例逐项校验相邻增量、路径连续性、需求守恒、双向负载和输入身份，详见[联合复核说明](release-0.5.0.md)。
- Streamlit AppTest 覆盖运行与切换场景。离线 Chromium 在 1260 和 390 像素宽度下检查四方案、三组门槛与展开路线。0.4.0 工作台的浏览器下载记录仍作为历史证据保留。

# 历史验收记录 · 0.4.0

2026 年 12 月 16 日。使用项目已有 Python 3.11 环境和本地 Chromium。原始实验引擎保持不变。

- 运行 python -m pytest -q。三角形网络覆盖 243 组需求和容量，每组枚举四种整项路径选择，共核对 972 种分配。另测共享容量、空网络、浮点阈值、割边去重、无法判定、布局变化和重算哈希后的错误下界。
- 运行 python scripts/validate_delivery.py。重放两份布局演示、六个内置案例和 180 组配对实验，逐项核对 CSV、JSON 和网页下载包。原实验矩阵与规划记录的范围见 [验证结果](../outputs/validation.json)。
- 使用 scripts/reroute_browser_qa.py 实测切换输入、旧结果失效、散点图、移动端页面宽度和两种容量场景下载。见 [浏览器记录](../outputs/ui/reroute-qa.json)。
- 使用 scripts/showcase_qa.py 在浏览器断网时检查 1260 与 390 像素宽度，切换四种方案、点选通道、比对指标。离线演示由 scripts/build_showcase.py 从样例包生成。
- 使用 python scripts/package_project.py --versioned 生成带版本号的 ZIP 和摘要。旧版安装记录与副本验证文件保留，版本以各自的 JSON 为准。

# 历史验收记录 · 0.3.0

日期：2026-11-12。原评价引擎 SHA-256 保持 911e2327b506fa9671d8613fed2256ffd489f13f1d17e006819ccd2ba80a4ef9，规划与扰动代码另有源码指纹。

## 当前工作区验证

- 开发环境与独立安装环境均通过160项测试。包含长中文id及较稠密变更请求导出、约束逐历史检查、配对扰动、额外实例/配置篡改拒绝。
- 旧303个运行记录、1759个保存方案项、891条历史抽查和7个精确参考点，保持原引擎和原数值结果；之前与0.1.1的完整数值对比证据保留在outputs/performance。
- 新增96个名义运行、1920次需求扰动评价全部复算；12个搬迁规划和演示规划逐条检查历史约束。实例任务集合、原始/汇总表及Hypervolume参考都纳入整包核验。
- 实际浏览器通过原优化/分析/导出流程；新流程通过真实需求表编辑、单独容量编辑、通道关闭、设备锁定、搬迁上限、请求变化后清除结果、零搬迁500条历史与三个下载规划包复算。
- 无页面异常，移动宽度无水平溢出。截图及视频在outputs/ui。

## 修复记录

- 合法长中文设备id和稠密请求导致规划清单超过128KB，原验证器拒绝自身导出；使用失败用例复现后调整请求/规划清单限制到4MB并通过回归。
- 鲁棒性核验最初未拒绝额外实例目录，现要求实例集合精确匹配配置，并核对保存的实例配置文件。已用额外目录与配置篡改回归验证。
- 13个规划包重新导出后保存的result.json字节不变；96个名义运行验证后复用，1920条扰动数值记录字节不变。
- 搬迁上限含数字和unlimited时，Plotly自动数值轴可能省略不限制组，现显式设置分类轴；实际浏览器断言该组存在。

## 交付副本

候选ZIP已解压到独立目录并确认导入来自副本源码。独立环境通过160项测试、CLI重规划与整包复算；六套完整记录归档在只有归档的副本中重打包后字节保持一致。

副本使用Streamlit 1.67实际启动，通过原优化/分析和新重规划两套浏览器流程，包含分类轴“不限制”组的实际图表断言。浏览器验收脚本在两处同步补充等待真实重绘和方向键展开多选框，随后在副本成功执行。独立浏览器实际下载的5个包再次逐一通过语义核验。

72个代码、脚本、测试、配置和运行文件与已验证副本逐字节一致。文档与证据补齐后重新生成最终ZIP；outputs/package-validation.json保存已测候选与代码哈希，dist/delivery.json标识最终交付ZIP，二者用途不同。

## 证据入口

- outputs/validation.json：整包模型、记录、派生表和新实验复算。
- outputs/install-validation.json：独立安装环境的软件版本、测试和规划/扰动核验。
- outputs/ui/qa.json、planning-qa.json：开发环境两套实际浏览器流程及下载验证。
- outputs/ui/independent-qa.json、independent-planning-qa.json：独立交付副本的两套实际浏览器。
- outputs/ui/independent-download-validation.json：独立浏览器实际下载的五个包逐一复算。
- outputs/package-validation.json：解压副本、归档保持和72个运行相关文件的哈希。
- outputs/robustness/validation.json、outputs/relocation/validation.json：新增实验核验。
- docs/replanning.md、docs/robustness.md、docs/release-0.3.0.md：使用、实际结果及边界。
- docs/history：旧版本验收，只作历史记录。

## 结论边界

数据为仿真。搬迁限制是设备台数，不是搬迁金额。压力是软目标，不保证全部通道满足容量；需求扰动均值/分位是描述统计，相关重复不作独立显著性结论。未增加车辆排队模型、真实工厂部署或远程发布；个人贡献必须结合本人实际掌握情况填写。
