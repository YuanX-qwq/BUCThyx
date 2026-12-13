> 示例输出截取：仅展示报告结构与关键数字，非正式评测结果。

# 数据质量报告 / Data Quality Report

- case_id: `sample-case-001`
- 工具: research-data-cleaning v1.0.0（纯标准库，确定性）
- 生成时间(UTC): 2026-12-13T10:25:38.412800+00:00
- 一致性自检: **PASS**（数字均由结果表重新计算比对）

## 1. 输入与规模

| 表 | 输入行 | 输出行 | 删除重复行 | 去重键 | 检测编码 | 分隔符 |
|-|-|-|-|-|-|-|
| assay_results.csv | 22 | 19 | 3 | Sample ID, Timepoint | utf-8-sig | ';' |

## 2. 字段级问题清单

| 表 | 字段 | 单位 | 行数 | 有效 | 缺失 | 缺失率 | 无效 | 异常标记 |
|-|-|-|-|-|-|-|-|-|
| assay_results.csv | Sample ID | — | 19 | 19 | 0 | 0.0% | 0 | 0 |
| assay_results.csv | Timepoint | — | 19 | 19 | 0 | 0.0% | 0 | 0 |
| assay_results.csv | Value | mg/L | 19 | 12 | 6 | 31.6% | 1 | 0 |
| assay_results.csv | Replicate | — | 19 | 19 | 0 | 0.0% | 0 | 0 |

### 缺失语义分级（不填补）

| 状态 | 单元格数 | 含义与处理 |
|-|-|-|
| invalid_text | 1 | 非数值文本：保留原值，不替换 |
| missing_below_lod | 1 | <LOD：左删失，保留边界，不填 LOD/2 |
| missing_blank | 3 | 空/NA/null：录入缺失，保留空白 |
| missing_not_detected | 1 | ND 等：未检出，不等于 0 |
| missing_sentinel | 1 | -999 等：哨兵值按缺失处理 |

## 3. 重复记录

- 重复组（唯一主键）：**2**
- 删除行：**3**（每组保留 1 条；其中同键值冲突记录 1 条）
- 保留优先级：缺失最少 → 有效位最高 → 原始行序最前；同键冲突不做平均/合并，差异逐条列在 `duplicates.csv`

| 表 | 键 | 保留行 | 删除行 | 类型 | 差异字段数 |
|-|-|-|-|-|-|
| assay_results.csv | `s-001|t0` | 3 | 2 | formatting_or_text_duplicate | 1 |
| assay_results.csv | `s-001|t0` | 3 | 4 | formatting_or_text_duplicate | 4 |
| assay_results.csv | `s-004|t0` | 10 | 11 | conflict_same_key | 2 |

## 4. 格式与单位转换

- 转换条数：**4**，全部保留 raw_value 与换算系数，可逆

| 换算 | 条数 |
|-|-|
| µg/L → mg/L | 1 |
| µg/mL → mg/L | 2 |
| μg/L → mg/L | 1 |

样例（完整见 `conversions.csv`）：

| 表 | 行 | 字段 | 原值 | 规范值 | 系数 |
|-|-|-|-|-|-|
| assay_results.csv | 10 | Value | 35.2 µg/mL | 35.2 mg/L | 1 |
| assay_results.csv | 12 | Value | (单位填在数值列) µg/mL |  mg/L | 1 |
...
