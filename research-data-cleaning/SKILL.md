---
name: research-data-cleaning
description: 科研表格数据清洗与质量报告。按数据字典与清洗工单，对仪器/公开汇总表做缺失值分级（空、NA、ND、NM、<LOD、-999 哨兵值）、异常值判定（物理上下限 + 稳健 MAD，只标记不改写）、重复记录识别（真实主键 + 大小写/空格/单位写法规范化）、格式与单位转换（编码、分隔符、科学计数法、千分位、小数逗号、µg/mL↔mg/L 等同量纲换算，保留有效位并可逆）、并产出与结果表逐项对账的数据质量报告。当用户给出科研测量表、数据字典、清洗工单，或要求"清洗数据/核对数据/去重/统一单位/出质量报告/检查缺失与异常"时使用。
---

# 科研数据清洗与处理（research-data-cleaning）

一个**确定性**、**零第三方依赖**（仅 Python 标准库）的表格清洗流水线。目标不是"跑一段通用脚本"，而是：每个字段的处理都有规则和依据，清洗结果能直接支撑下游统计，整个过程可按记录复跑、逐字段核对。

输入 → 输出：

```
/input  (case.json, 数据表*.csv/.tsv/.xlsx, 数据字典 *.json/.yaml/.md, 清洗工单 *.md)
   │  python3 scripts/clean.py --input /input --output /app/output
   ▼
/app/output
   ├── result.json            # 机器可读总结果（含 case_id 与 output_contract 全部字段）
   ├── cleaned_<表名>.csv      # 清洗后表（列序/列名不变）
   ├── field_issues.csv       # 字段级问题清单（缺失/无效/主键缺失/单位混合）
   ├── cell_status.csv        # 单元格级审计：原值 → 规范值 → 原因 → 动作
   ├── duplicates.csv         # 重复组、保留/删除行、差异明细
   ├── conversions.csv        # 每条换算/格式规范化的系数与可逆性
   ├── outliers.csv           # 异常值判据、中位数/MAD、逐条理由
   ├── statistics.csv         # 字段级描述性汇总（不推断总体）
   ├── quality_report.md      # 人读质量报告（数字与上面各表一致）
   ├── rules_effective.json   # 本次实际生效的字段规则
   ├── run_log.json           # 运行日志（输入哈希、步骤、耗时、告警）
   ├── raw_inputs/            # 原始输入只读快照（回退用）
   └── figures/*.svg          # 分布诊断直方图（可选）
```

## 一、什么时候用 / 不用

**用**：表格里出现空白/`NA`/`ND`/`-999`/`<0.05`；同一批样品在多处出现；单位混写（`mg/L`、`mg l-1`、`µg/mL`、`Î¼g/mL`）；编码乱码、分号/制表符分隔、科学计数法、千分位；需要"数据质量报告 + 可复核证据"。

**不用**：统计建模/假设检验、出版级图表排版、数据库运维、实验方案设计、论文写作。这些不在本 Skill 范围，遇到时明确说明并只交付清洗层结果。

## 二、一次完整调用（推荐路径）

```bash
# 1) 确认 SKILL_DIR（本文件所在目录），并看清输入
ls -la /input
python3 --version

# 2) 跑清洗（默认输出到 /app/output）
python3 "$SKILL_DIR/scripts/clean.py" --input /input --output /app/output

# 3) 独立复核（只读产物，不依赖运行期内存）
python3 "$SKILL_DIR/scripts/clean.py" --verify --output /app/output
```

- 没有 `python3` 就用 `python`；两者都要试一次，不要因为一个命令不存在就放弃。
- 3 个案例 × 3 次重复都在 900 秒内可完成：2 万行 × 6 列约 2 秒，纯 CPU、无网络、无随机性（`--seed` 只记录不改结果）。
- 想改规则：复制 `rules/default_rules.json`，改字段值后用 `--rules my_rules.json` 覆盖；**不要**改脚本里的默认值。

## 三、脚本按什么规则处理（可核对）

| 环节 | 规则 | 证据落点 |
|-|-|-|
| 编码 | 对 utf-8/utf-8-sig/gb18030/gbk/big5/cp1252/latin-1 逐一试解码并按"替换字符、C1 控制符、科学符号、伪汉字"打分；`µg/mL` 不会被误判成汉字 | `run_log.json`、表级 `encoding_detected` |
| 分隔符/前导行 | 在 `, ; \t |` 中按列数一致性选；跳过仪器前导说明行 | `notes` |
| 缺失 | 分 6 类：空/NA、NM（未测）、ND（未检出）、`<LOD`（左删失）、`-999` 哨兵、非数值文本。**一律不填补，不用 LOD/2，不把 ND 当 0** | `cell_status.csv`、`statistics.csv.status_breakdown` |
| 主键与重复 | 主键取字典 `is_key`，否则识别 ID/样品/编号/批次/时间点类字段；规范化为 NFKC+casefold+去空白+连字符统一后分组；保留"缺失最少 → 有效位最高 → 行序最前"；**同键冲突不平均、不合并**，差异逐条列出 | `duplicates.csv` |
| 单位 | 只在同量纲内十进制精确换算（液相 mg/L 系、气相 mg/m³ 系、固相 mg/kg 系互不混换）；表头括号内的单位也会被识别；无摩尔质量时摩尔浓度拒绝换算 | `conversions.csv`、`rules_effective.json` |
| 精度 | 用 `Decimal`，记录换算系数与原值，输出不额外截断有效位；千分位/小数逗号只改写法不改值 | `conversions.csv` |
| 异常值 | 物理上下限（字典 min/max/LOD）+ 稳健 MAD（`|x−median| > 3.5×1.4826×MAD`，n≥8）；**只标记，不删除、不盖帽、不替换** | `outliers.csv` |
| 统计 | 只给描述性汇总；多单位字段拒绝跨单位汇总，改为按单位分组 | `statistics.csv` |
| 报告 | 从磁盘上的清洗表重新计算行数/空白数，与内存计数逐项比 → PASS/FAIL | `quality_checks`、`quality_report.md §6` |

## 四、output_contract 怎么填

评测时 `/input/case.json` 可能给出 `output_contract`（字段名到说明的映射）。脚本会：

1. 读取契约的全部键（支持 `output_contract` / `outputContract` / `required_outputs`，支持嵌套）；
2. 按语义把每个键映射到实际产物（`cleaned_table`→清洗表路径、`field_issue_list`→问题清单、`duplicate_report`→重复组、`unit_conversion_log`→换算表、`quality_report`→报告+自检、`summary`→摘要……）；
3. 把映射依据写进 `result.json.contract_mapping`，未识别的键给出"产物索引 + 摘要"，**不编造数值**；
4. `result.json` 顶层同时保留 `case_id` 与全部契约键。

Agent 的自检动作：打开 `result.json`，确认 `case_id`、契约里每个键都在、`status` 是 `success`/`partial`；缺键就从 `artifacts` 里补，不要凭空写。

## 五、失败与异常（必须如实说明，不得静默）

| 情况 | 脚本行为 | Agent 应做什么 |
|-|-|-|
| 没有 `case.json` | 用输入目录名作 `case_id`，按标准字段输出 | 在最终答复里说明"未发现 case.json，已按标准契约输出" |
| 表为空 / 全列缺失 | 该表记为 `failed` 或字段 `n_valid=0`，整体 `status=partial` | 说明是哪张表、哪一列，不要补造数据 |
| xlsx 缺 openpyxl | 该表 `failed`，写明原因 | 可提示安装 `openpyxl` 后重跑；其余表照常交付 |
| 编码彻底失败 | 保留 `U+FFFD` 并计数，仍输出 | 指出可疑列，建议人工确认编码 |
| 单位无法换算（缺摩尔质量/跨量纲） | 值保留、原单位保留，标 `unit_unresolved` | 在答复里列出这些行，说明未强行换算 |
| 主键冲突 | 保留一条 + 差异表 | 指出冲突键，请人工裁定（脚本不替人做科学判断） |
| 脚本异常退出 | 仍写 `result.json`（`status=failed` + 错误） | 按 `docs/FALLBACK.md` 完成最小手工交付，并标注受限 |

## 六、最小调用示例（**示例数据，非正式评测结果**）

`examples/sample_case/input/` 内含一份合成的脏数据（`;` 分隔）：同一样品三种写法、`-999`、`ND`、`<0.05`、`µg/mL`、千分位、全角数字、同键冲突、超物理上限值。需要验证编码嗅探时，先运行 `python3 "$SKILL_DIR/examples/sample_case/rebuild_inputs.py" --gb18030` 生成 GB18030 变体。

```bash
python3 "$SKILL_DIR/scripts/clean.py" \
  --input "$SKILL_DIR/examples/sample_case/input" \
  --output /tmp/sample_out
```

示意输出（`examples/sample_case/expected/` 内为同一次运行的真实截取，仅作接口示意）：

- 22 行输入 → 19 行输出，删除 3 行；重复组 2 个（1 组只有写法差异，1 组同键值冲突）
- `Value`：有效 12、缺失 6（空 3 / ND 1 / `-999` 1 / `<LOD` 1）、无效 1、异常标记 2
- `µg/mL → mg/L` 系数 1；`1,234.5 µg/L → 1.2345 mg/L`；`1.23E+03 μg/L → 1.23 mg/L`
- 一致性自检 8 项全 PASS

## 七、边界与不适用范围

- 不推断总体、不做假设检验、不给置信区间（组织方 workorder 明确禁止推断与填补）。
- 不做出版级图表；SVG 直方图只用于分布/异常诊断。
- 不处理 PDF 正文抽取、图像识别、数据库权限；这些是上游/下游环节。
- 只清洗"表"，不改写原始文件；所有改动都在 `raw_inputs/` 快照之外的新文件里。

## 八、版本与维护

- 版本：1.0.0（`scripts/clean.py` 顶部 `VERSION`），规则版本见 `rules/default_rules.json.version`。
- 依赖：Python ≥ 3.8，标准库；`openpyxl`、`PyYAML` 为可选增强。
- 变更记录：`CHANGELOG.md`；方法细节：`docs/method.md`；限制：`docs/limits.md`。
