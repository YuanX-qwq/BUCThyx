# 脚本不可用时的最小手工交付（Fallback）

只有在 `scripts/clean.py` 无法运行时才走这里。目标不是"做完整个清洗"，而是**保留可复核证据 + 明确说明受限**，避免静默失败或用编造结果充数。

## 0. 先确认是不是环境问题

```bash
which python3 || which python
python3 -c "import sys; print(sys.version)"
python3 scripts/clean.py --input /input --output /app/output   # 看完整报错
```

常见可修复原因：没有 `python3`（改用 `python`）、路径不对（用绝对路径）、输出目录不可写（改 `--output /app/work/out` 后复制）、xlsx 缺 openpyxl（`pip install openpyxl` 或用其他表继续）。

## 1. 仍失败时的最小动作（30 分钟内可完成）

1. **原值快照**：把 `/input` 下所有文件复制到 `/app/output/raw_inputs/`，记录每个文件的 sha256。
2. **字段级问题清单**（`field_issues.csv`，至少这几列）：
   `table,field,issue,count,detail,action`
   - 缺失：按 `blank / ND / NM / <LOD / sentinel / invalid` 分别计数，**不填补**
   - 重复：列出主键与重复组行号
   - 单位：列出同列出现的不同单位
3. **一张可复核的换算示例**：任选一条单位/格式转换，写清 `raw_value, raw_unit, canonical_value, canonical_unit, factor`，并说明为何可逆。
4. **`result.json` 最小字段**：

```json
{
  "case_id": "<从 case.json 或目录名>",
  "status": "partial",
  "tool": {"name": "research-data-cleaning", "version": "1.0.0-fallback"},
  "artifacts": {"raw_inputs": "raw_inputs/", "field_issues": "field_issues.csv"},
  "uncertainty": ["脚本未运行：<具体错误>", "仅完成问题清单与示例换算，未生成清洗表"],
  "quality_checks": [{"check": "fallback", "result": "FAIL", "detail": "未达到自动清洗的完整交付"}]
}
```

5. **有 `output_contract` 时**：逐键填 `null` 并在 `uncertainty` 里写明"该字段因脚本失败未产出"，不要填貌似合理的假数据。

## 2. 绝对不要做

- 不要用列均值/中位数填补缺失，或把 `ND` 写成 0。
- 不要删除异常值来让统计"好看"。
- 不要凭字段名猜单位换算（如把 `µg/m³` 当 `µg/mL`）。
- 不要在 `result.json` 写没有对应文件或计算的数字。
