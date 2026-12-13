# SUBMISSION

作品：`analysis-pipeline` — 五阶段科研数据分析 Skill（导入与字段对齐 → 清洗 → 统计 → 可视化 → 报告数字回填）
题目：Agentic Science Playground / agent-6aefb2fd「多步骤数据分析 Agent：给出结果，也保留计算依据」

## 一、好任务：这道题解决什么真实问题

科研数据分析的失败很少发生在"不会算"，而是发生在一列一列接起来的时候：清洗脚本读一次 CSV、统计脚本再读一次（编码不同、缺失记号不同、单位不同），图是第三个脚本按自己的口径画的，报告里的数字则来自第四次手抄。每一个环节单独看都对，合起来没人能回答三个问题——**丢了多少行、用了哪个检验、正文里的数字来自哪张表**。

这道题值得做，因为它把"可复核"变成硬约束：交付物不是一张图或一段结论，而是从原始文件到正文数字的完整链条，链条上任一环都能被第三方单独检查、单独重跑。

## 二、好作品：怎么用，关键流程，输入输出，适用条件

一条命令：

```bash
python3 /skills/weekly-skill/pipeline.py --input /input --output /app/output
```

**五个阶段，各有契约**（每阶段写 `stages/0N_<name>.json`：状态、输入签名、产物、指标、耗时、类型化错误）：

| 阶段 | 做什么 | 关键设计 |
| --- | --- | --- |
| ingest | 盘点文件（大小/sha256/编码/分隔符），读 CSV/TSV/SQLite/XLSX 与 `case.json` 内联表，**统一物化成一份 UTF-8 CSV/表**，产出 `field_map.json` | 下游三个引擎只读同一份字节，这是"换台机器同一个数"的前提；单位冲突、类型冲突、声明列缺失逐条记录 |
| clean | 整行去重、缺失/哨兵值标记、稳健异常值标记、单位归一，逐单元格记录改动 | 只标记不删除、不插补；行数账本 `rows_in → rows_out` 可对账 |
| analyse | 逐组正态性/方差齐性检查，再选 Welch/Student/配对 t、Mann-Whitney、ANOVA/Welch ANOVA/Kruskal-Wallis；效应量与区间；Holm 多重比较 | 检验方法由前提检验的结果决定，并写进报告 |
| figure | 按"意图 × 数据形态"选图型，图注由同一批统计量生成，导出后**回读 SVG 做 12 项检查**，毫米画布 + 300 dpi 预览 | 图不是装饰：坐标轴、误差线定义、n 都来自统计结果 |
| report | 生成 `numbers.json`（每个数字含 value/display/unit/source/rule），用模板渲染简报，再**审计 10 项** | 正文数字、表格、图同源于一个文件；审计不过则整链失败而不是发出一份漂移的报告 |

**输入**：一个目录，含 `case.json`（`case_id`/`task`/`output_contract`/`data_dictionary`/`group_column`，可选内联表）、可选 `task.md`、以及任意深度的 `.csv/.tsv/.sqlite/.xlsx`。

**输出**：`result.json`（含 case_id、五阶段台账、字段对齐、清洗账本、统计、图、契约映射、检查、不确定性与边界、产物清单、provenance）、`report.md`、`numbers.json`、`report_audit.json`、`field_map.json`、`run_log.jsonl`、`stages/*.json`、`cleaned/*.csv`、`figures/fig1.svg|png`、`evidence/*`。

**异常与续跑**：`INPUT_MISSING` / `NO_TABLE` / `NO_ROWS` / `ENGINE_FAILED` / `REPORT_AUDIT_FAILED` 等类型化错误；引擎"有产物但某项检查未过"记为 `partial` 并在报告里点名，不隐藏；`--resume` 按"输入哈希 + 代码哈希"跳过未变的成功阶段；`--fail-at` 可现场演练恢复；`--audit` 不重跑即可复核已有产物。

**适用边界**（详见 `docs/limits.md`）：单表主分析（多表可，但只做主分析 + 其余描述）；不支持配对/区组/生存/混合模型、不做因果推断、不插补、不删异常值、不做期刊模板排版、不读 Parquet/SAS/Stata。

## 三、好效果：对比与证据

**与"一个脚本一把梭"相比，差别在可核查项上，而不是图好不好看：**

| 检查点 | 常见做法 | 本作品 |
| --- | --- | --- |
| 清洗影响 | 只说"已清洗" | 152→150 行、去重 2、缺失标记 5、异常 2，且与清洗表实际行数对账（`row_ledger_consistent`） |
| 多源一致 | 各脚本各自读文件 | 统一物化 + `field_map.json` 记录编码/分隔符/sha256/单位冲突 |
| 方法选择 | 默认 t 检验 | 先 Shapiro/Levene，再决定 Welch 还是 Student，报告写明 |
| 正文数字 | 手抄 | `numbers.json` 单一来源 + 10 项审计（占位符、逐字出现、p 与检验一致、图检通过） |
| 失败 | 崩了重来 | 阶段台账 + `--resume`（演练：`figure` 注入失败 → 前 3 阶段 skipped，后 2 阶段重跑，`--audit` PASS） |
| 复跑 | 结果随机器变 | 同输入两次运行 `report.md`/`numbers.json`/`report_audit.json`/`field_map.json` 四个文件 sha256 逐字节一致 |

**自测覆盖 10 个夹具**（`tools/run_all.py`，期望值与实测 10/10 一致）：脏 iris（152 行）、concrete（201 行）、SQLite 双表、GB18030 中文表头、`case.json` 内联表、5 行小样本、20 000 行大表（全链约 20 秒）、混合量纲（partial，图检 11/12 并点名）、仅表头（`NO_ROWS`）、0 字节（`NO_TABLE`）。

**诚实声明**：本题官方 3 个案例（UCI Concrete / Iris / Wine + SQLite）由平台在评测时注入 `/input`，本地无法下载（拉题返回 `datasets: []`）。上述夹具为同结构公开数据与合成脏数据，用于自测与回归；官方案例上的表现以平台评分为准。`output_contract` 的字段在本地未知，`result.json` 用 `contract_mapping` 按关键字回填并在缺项时标 `not_produced`，不伪造。

**可复核入口**：`report.md`（结论）→ `numbers.json`（每个数字的来源与规则）→ `report_audit.json`（10 项一致性）→ `stages/*.json`（每阶段做了什么）→ `field_map.json`（列在清洗前是什么）。
