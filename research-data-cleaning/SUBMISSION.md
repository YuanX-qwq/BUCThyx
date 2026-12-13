# SUBMISSION — research-data-cleaning（科研数据清洗与处理）

- 作品形态：可被 Agent 直接调用的 **Skill**（`SKILL.md` + 确定性脚本 + 外置规则 + 文档 + 最小示例）
- 版本：1.0.0 ｜ 依赖：Python ≥3.8 标准库（`openpyxl`/`PyYAML` 可选）
- 入口：`python3 scripts/clean.py --input /input --output /app/output`

## 一、好任务：为什么值得做

科研数据进入分析前的清洗，是"单看都不难、真实课题里必须一次做对、反复做对、还要让别人核对"的那类工作。本题三个真实痛点：

1. **缺失不是一种东西**。空白可能是没测，`ND` 是未检出，`<0.05` 是低于检出限，`-999` 是仪器哨兵。均值一填，这四类全变成"测到了均值"，后续分析会把清洗引入的差异当成实验现象。
2. **重复不是"整行相同"**。`S-001` 与 `s-001 ` 是同一个样品，`12.5` 与 `12.50` 是同一次测量，`mg/L` 与 `mg l-1` 是同一个单位。只删完全相同的行，重复会留在表里。
3. **报告与结果表对不上**。自然语言写的"缺失率 5%"没人能复核；报告数字必须能从结果表重算出来。

这道题的价值不在"支持多少格式"，而在于把**字段级规则、逐单元格证据、报告与结果的一致性**做成可复跑的工程件。

## 二、好作品：怎么用、关键流程、适用条件

### 2.1 一次调用

```bash
python3 scripts/clean.py --input /input --output /app/output
python3 scripts/clean.py --verify --output /app/output     # 独立复核
```

脚本自动：探测编码/分隔符/前导行 → 载入数据字典（JSON/YAML/Markdown 表格，或 `case.json` 内嵌）→ 逐字段解析与分级 → 主键去重 → 同量纲单位换算 → 异常值标记 → 写清洗表与五类证据 → **从磁盘重算**所有报告数字并逐项对账。

### 2.2 输入 / 输出契约

- 输入：`/input/case.json`（含 `case_id`、可选 `output_contract`、`materials`）、数据表（csv/tsv/xlsx/json）、数据字典、清洗工单。
- 输出：`/app/output/result.json`（含 `case_id` + 契约全部字段 + 证据索引）、`cleaned_*.csv`、`field_issues.csv`、`cell_status.csv`、`duplicates.csv`、`conversions.csv`、`outliers.csv`、`statistics.csv`、`quality_report.md`、`rules_effective.json`、`run_log.json`、`raw_inputs/`、`figures/*.svg`。
- `output_contract` 的每个键都会按语义映射到实际产物，映射依据写入 `contract_mapping`；未识别键给"产物索引 + 摘要"，**不编造数值**。

### 2.3 关键方法（与"通用脚本"的差别）

| 环节 | 通用做法 | 本作品 |
|-|-|-|
| 缺失 | 列均值/中位数填补 | 6 类分级、**一律不填补**、逐单元格留痕；`<LOD` 保留 `<` 边界而非填 LOD/2 |
| 重复 | 删整行相同 | 真实主键 + NFKC/casefold/去空白规范化；区分"格式重复"与"同键冲突"；冲突**不平均**，差异逐条列出 |
| 单位 | 正则替换或不管 | 按量纲分组（液相/气相/固相），**跨量纲拒绝换算**；表头内嵌单位识别；十进制精确换算、系数留痕、可逆 |
| 异常 | 3σ 删除或盖帽 | 物理上下限 + 稳健 MAD（中位数/MAD 抗污染），**只标记**，逐条给理由 |
| 报告 | 自然语言描述 | 报告数字从磁盘结果表重算，8 项一致性自检给 PASS/FAIL |
| 复跑 | 覆盖原文件 | 原始快照 + 输入 SHA-256 + 生效规则 + 运行日志；确定性（两次运行结果逐字节等价，时间戳除外） |

### 2.4 创新点（相对基础 Agent 的增量能力）

1. **字典驱动的字段级策略**：单位、上下限、检出限、主键、缺失编码都从字典读取；字典缺失时退化为通用规则并显式标注"未覆盖"。
2. **编码可信度评分**：解决 GB18030 把 `µg/mL` 读成汉字（`礸/mL`）导致单位体系整体失效的真实陷阱。
3. **量纲隔离的单位换算**：`µg/m³` 不会被当成 `µg/mL`；摩尔浓度缺分子量时拒绝换算。
4. **报告-结果一致性自检**：把"报告数字对不对"变成机器可判定的检查项。
5. **冲突可见**：同键不同值不静默取一个，而是保留一条 + 差异表，把科学判断交还给人。
6. **失败可回退**：原始快照 + `status=partial/failed` + 不确定性与受限说明，不静默掩盖。

### 2.5 适用条件与不适用

适用：表格型科研测量数据（仪器导出、公开汇总表转录）、需要可复核清洗与质量报告的场景。
不适用：总体推断/假设检验、出版级图表、PDF/图片表格抽取、跨表 join、数据库权限治理。详见 `docs/limits.md`。

### 2.6 文件地图

```
SKILL.md                       # 触发条件、调用方式、规则、异常处理、示例
scripts/clean.py               # 全流程实现（stdlib only）＋ --verify
rules/default_rules.json       # 外置规则（哨兵、去重、异常阈值、不填补策略）
docs/method.md                 # 每个判断的依据
docs/limits.md                 # 边界与已知限制
docs/FALLBACK.md               # 脚本不可用时的最小手工交付
docs/rules-reference.md        # 规则与字典字段参考
docs/dictionary-template.json  # 数据字典模板
examples/sample_case/          # 合成示例输入 + 示例输出截取（明确标注为示例）
examples/sample_case/rebuild_inputs.py  # 重建 UTF-8 / GB18030 两种输入
```

## 三、好效果：有没有对比、效果如何

> 说明：平台用 3 个隐藏案例做正式评分，参赛者看不到题面数据，因此下面是**本地可复现对照**（同一份合成脏数据、同一台机器），不是平台分数，也不冒充正式案例结果。

### 3.1 对照设置

- 数据：`examples/sample_case/input`（22 行，含 3 行重复/2 组、6 处缺失、1 处哨兵、1 处 `<LOD`、4 种单位写法、1 处单位列错位、1 处全角数字、1 处无效文本、1 处超物理上限）
- 真值：示例数据生成时已知（19 条唯一记录的目标值）
- 基线：`dev/baseline_naive.py`，实现题面描述的典型做法（均值填补、`-999` 当数值、只删整行重复、不统一单位）
- 本作品：`scripts/clean.py`

### 3.2 结果

| 指标 | 朴素基线 | 本作品 |
|-|-|-|
| 与真值不符的值单元格 | **11** | **0**（1 处无效文本按原样保留并标 invalid，不计为填补） |
| 缺失被误填 | **7** | **0** |
| 残留重复行 | **3**（22 行全留） | **0**（删除 3 行，冲突差异逐条记录） |
| 单位写法种类 | **6**（`mg/L`/`mg l-1`/`µg/L`/`μg/L`/`µg/mL`/空） | **1**（`mg/L`） |
| `<LOD` 处理 | 填成均值 | 保留 `<0.05`，不计入统计 |
| 报告与结果表一致性 | 无自检 | **8/8 PASS**（含空白计数、行数、哨兵残留、字段统计覆盖） |
| 描述性统计受污染 | 均值 727.65（被 `-999` 与 `9999` 拉偏） | 中位数 10.45；`9999` 标为异常值但保留 |

### 3.3 稳定性与效率（本地）

| 场景 | 结果 |
|-|-|
| 2 万行 × 6 列 | 1.8 秒，`status=success`，自检全 PASS |
| 同一输入运行两次 | `result.json` 除 `provenance.generated_utc` 外完全一致 |
| UTF-8 与 GB18030 同一数据 | 输出一致（编码嗅探生效） |
| 空表 + 损坏文件 + 正常表混放 | 正常表照常清洗；空表标 `failed`；整体 `status=partial` 并写明 |
| 无 `case.json` / 无字典 | 用目录名作 `case_id`，退化为通用规则并在 `uncertainty` 标注 |
| 全列缺失 / 多单位同列 | 不跨单位汇总；给 `unit_mixed_no_canonical` 问题记录 |
| 单位无法换算（跨量纲） | 值与原单位保留，标 `unit_unresolved`，不强行换算 |

### 3.4 可核验方式

```bash
python3 scripts/clean.py --input examples/sample_case/input --output /tmp/o
python3 scripts/clean.py --verify --output /tmp/o        # 逐项打印 PASS/FAIL
diff <(cut -d, -f1-7 /tmp/o/cleaned_assay_results.csv) examples/sample_case/expected/cleaned_assay_results.csv
```

`expected/` 中的文件是同一次运行的真实截取，仅用于说明接口与输出形态。

## 四、诚实声明

- 未提交任何预制答案或正式测试输出；三个隐藏案例由平台注入，脚本每次实际运行。
- 本地对照只证明"在同一份已知真值数据上，规则化清洗优于朴素做法"，不代表平台评分。
- 已知限制见 `docs/limits.md`（字典格式、短代码列识别、日期歧义、xlsx 公式等）。
- 本作品已发布到公开仓库：<https://github.com/YuanX-qwq/BUCThyx>（目录 `research-data-cleaning/`，入口 `SKILL.md`），无需登录即可查看；仓库内另附 `README.md` 说明入口与自测命令。
