# 数据格式与导入说明

内置场景来自固定随机种子 42。包括 6、12、20 台设备，以及普通容量和瓶颈容量，共六个 ZIP；生成器位于 src/workshop_opt/scenarios.py。

## ZIP 结构

支持未加密的 STORE 或 DEFLATE 压缩。程序对实际解压输出计数，并校验结束标记、实际长度和 CRC，不只依赖 ZIP 声明的大小。

ZIP 根目录必须恰好含有 scenario.json、machines.csv、flows.csv，不能包含额外目录或文件。单个上传和全部解压内容均不得超过 4 MiB。程序在内存中读取，不把 ZIP 任意路径解压到磁盘。

scenario.json 保存：schema_version、id、width、height、data_source、generator_seed、slots、nodes、edges、initial_assignment。当前 schema_version 为字符串 1.0。

- width、height、坐标、尺寸、通道长度均以 m 为单位，原点在车间左下角。
- data_source 只能为 synthetic 或 user_provided；用户声明来源不等于经过第三方审计。
- slots：id、x、y、width、height、access_node；x/y 是矩形左下角，入口节点必须在工位边界。
- nodes：id、x、y。相交通道若需要连接，应增加共同节点。
- edges：id、source、target、capacity。每条边是双向共享容量的物理通道；capacity 单位 tasks/h。不要为两个方向重复建边。
- initial_assignment：按 slots 顺序列出的设备 id 数组，必须是尺寸可行的一一映射。

## 设备 CSV

列名为 machine_id,name,width_m,height_m。宽高为设备实际尺寸，不能为零；设备在工位内居中，不旋转。支持 UTF-8 和 UTF-8 BOM。

## 需求 CSV

列名为 from_machine,to_machine,tasks_per_hour。列名必须唯一完整，不能包含额外列或行尾多余字段；正确表头且没有数据行时才表示零需求。需求是有方向的运输任务次数/小时。重复的设备对合并求和，不能含负数、非有限数值或非零自流转；缺少的设备对视为零。

不能把重量、频率、搬运次数混用。若原始数据是件/天，应先按明确的工时、每次载量转换为 tasks/h，并保存转换依据。

## 校验与范围

设备数 1～40，设备数必须等于工位数；节点最多 400，物理边最多 1000，需求条目最多 1600。缺失 id、重复 id、尺寸错误、重叠、穿越工位的通道、非法入口、不连通的工位网络均报错。

内置图上的入口支路位于工位边界与横向走廊之间；纵向通道沿工位间的间隙通过。所有内置设备尺寸都能容纳到任何候选工位，导入实例可使用不同尺寸限制。

数值稳定性限制：所有物理数值绝对值最多 1e9；严格正的尺寸和容量最少 1e-6；需求可为零。设备名称最多 200 字符，generator_seed 为 null 或 0～2^32-1 的整数。这些是本实现的支持范围，超出时明确拒绝，而不是接受后产生无穷目标。

整数与浮点形式的同一个物理数值会在序列化和哈希时统一为浮点表示，避免 CSV 往返改变场景身份。每条原始需求先校验，再合并重复对。

## 从模板开始

可在“导出与复现”页下载内置场景 ZIP，解压后编辑三个文件，再按相同根目录结构打包导入。保留一份未修改模板，逐步替换设备尺寸、需求与容量，便于定位校验问题。

命令行也接受一个自包含 JSON：在上述场景字段中增加 machines 与 flows，其字段采用内部模型格式。常规使用推荐 ZIP，避免两种 CSV 与 JSON 字段名混淆。
