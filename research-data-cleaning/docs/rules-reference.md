# 规则配置参考（rules/default_rules.json）

`clean.py` 的默认值内置为兜底，`rules/default_rules.json` 是显式可读版本。用 `--rules 路径` 覆盖时，只覆盖你写出的键（浅合并）。

| 键 | 作用 | 默认 |
|-|-|-|
| `sentinels` | 视为缺失的数值哨兵（字符串形式） | `-999, -9999, -99999, -8888` |
| `imputation.enabled` | 是否填补缺失 | `false`（禁止；脚本不实现填补） |
| `duplicates.key_source` | 主键来源顺序 | 字典 `is_key` → ID/样品/编号/批次/时间点 字段 |
| `duplicates.keep_priority` | 重复组保留顺序 | 缺失最少 → 有效位最高 → 行序最前 |
| `duplicates.conflict_policy` | 同键值冲突处理 | `report_only_no_averaging` |
| `outlier.mad_k` | 稳健阈值倍数 | `3.5` |
| `outlier.min_n` | 启用 MAD 的最少样本 | `8` |
| `outlier.action` | 异常值动作 | `retained_flagged`（只标记） |
| `units.base` | 基准单位（文档用） | `mg/L` |
| `units.unresolved_policy` | 无法换算时 | `mark_unit_unresolved_keep_raw` |
| `dates.timezone` | 时区处理 | 保留原偏移，不转换 |

## 字段级覆盖（在 case 目录放 `dictionary.json` 更优先）

字典条目支持的键（大小写不敏感，中英文别名均可）：

```json
{
  "name": "Value",              // 也可用 field/column/字段/变量
  "unit": "mg/L",               // 也可用 units/单位/canonical_unit
  "min": 0, "max": 500,         // 也可用 最小值/最大值/physical_min/physical_max
  "lod": 0.05,                  // 检出限/detection_limit
  "loq": 0.15,
  "type": "float",              // float/int/string/date
  "is_key": false,              // 主键/primary_key
  "aliases": ["NO3", "硝酸盐"],  // 列名别名
  "missing_codes": ["-999","ND"],
  "molar_mass": 62.0,           // 仅摩尔浓度换算需要
  "description": "浓度，标准单位 mg/L"
}
```

## 什么时候该改规则

- 该领域有仪器专用哨兵值（如 `-8888`、`9999`）→ 加进 `sentinels`。
- 团队规范要求异常值也排除 → **不要**改脚本默认；在分析阶段按 `outliers.csv` 排除，保留"标记但不改写"的清洗表。
- 需要新的单位 → 在 `rules/default_rules.json` 里加（脚本内置表为准，新增需同步 `_UNIT_DEFS`）。
- 重复主键不是 ID 而是"样品+时间+批次" → 在字典里给这三个字段都标 `is_key: true`。
