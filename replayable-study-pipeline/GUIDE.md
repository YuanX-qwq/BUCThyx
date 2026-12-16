# 五阶段流程 v1

使用本包脚本和现场数据。验证环境为 CPython 3.9.23、NumPy 2.0.2、SciPy 1.13.1、Matplotlib 3.9.4、Pillow 11.3.0，SQLite 来自标准库。在独立环境可从 PyPI 运行 pip install numpy==2.0.2 scipy==1.13.1 matplotlib==3.9.4 pillow==11.3.0。评测优先用现场兼容版本。

## 最小示例（合成，非正式答案）
在 Skill 目录执行 python -B selftest.py demo，demo 必须尚不存在。程序构建 SQLite 表 sample，id 为文本观测编号，arm 为独立组，signal 为 mV。A 组有效数据 1、2、3，B 组 3、4、5，另有空值、越界和同 ID 冲突。示意结果 v1/report.md 中均值分别为 2 和 4，误差线为样本 SD 各 1，A−B 为 −2 mV。示例随后修改测试库、生成 v2 并模拟整组缺失，故结束时数据库不是 v1 原件。复现实验应重跑自测到新目录。

## 新数据
复制脚本并按实际字典写 UTF-8 plan.json，以下仅为示例。database 与可选 snapshot 相对 plan 所在目录。
```json
{"database":"study.sqlite","table":"sample","id":"id","group":"arm","value":"signal","unit":"mV","order":["A","B"],"missing":[-999],"scale":1,"offset":0,"min":0,"max":10,"basis":"Example dictionary, section 1","method":"descriptive"}
```
id 必须为全表唯一的观测键。默认隔离所有重复 ID；复合键、合法重复和特殊冲突策略应改写 ingest 和 clean。order 为精确字符串列表，未映射的组会单列计数，检查是否遗漏。missing 对原始类型匹配，目标值=原值×scale+offset，min 和 max 可省略，含端点。缺失哨兵与范围不可照抄。method 用 descriptive 或有 independence_basis 的 welch，后者只适合独立组，按 order 前减后，多组时返回总体和成对结果。示例每组至少两条才能画 SD，单例请改为原始点并标注无方差估计。

1. python -B source_check.py study.sqlite 查看表结构。可追加表名和 UTF-8 CSV 路径做投影列文本多重集对账，保留重复次数，SQL NULL 不等于空串。数值格式差异需要另行解释。
2. python -B pipeline.py plan.json work_v1。输出 raw.json（原始查询及字段）、clean.json（每行去向）、analysis.json（全精度统计）、plot.json 和 figure.png/txt/json（图及依据）、report.md、checkpoints.json。检查点同时记录输入、代码、库版本、产物哈希和每步耗时。正常运行输出 complete。
3. python -B verify.py plan.json work_v1。从原始查询按保留行号重新计算均值、样本 SD 和中位数，检查表格、方向、图注、误差端点和文件哈希。它不判定工单语义，须另查方法适用性和所有排除决策。
4. 同命令重跑时完整阶段复用，已登记文件哈希不符则从最早受损步骤重算。失败查看 error.step 和 message，旧产物只认检查点中有效的前缀。修复临时权限等问题后可续跑。输入、代码、配置或环境变化应新建 work_v2，保留旧版和旧输入。SQLite 仅用无活动写入的稳定快照。不要并发写同一路径。

## 扩展接口
analysis_core.describe 用线性分位数与样本方差；contrast(a,b,kind) 支持 welch、pooled、paired，双侧，默认 95% 均值差区间，配对输入必须已按键对齐。omnibus 接收组名字典，描述性 η² 使用组间平方和占比，独立成对 Welch 给 Holm p 与 Bonferroni 区间。association 的 Fisher 区间仅针对 Pearson。bootstrap 使用固定种子和百分位区间，独立行或成对重采样，不适合簇。figure_qc.xy 检查数值散点或折线，interval 检查垂直误差端点，matrix 核对矩阵和色标。新增步骤须登记依赖文件、更新校验器和自测，并将实际使用的代码与版本写进交付记录。
