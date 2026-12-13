# 变更记录

## 1.0.0（2026-12-13）

首个提交版本。

- 新增 `scripts/clean.py`：编码/分隔符/前导行探测，字段解析与缺失分级，主键去重，同量纲单位换算，异常值标记，质量报告与一致性自检，`--verify` 独立复核。
- 新增 `rules/default_rules.json`：哨兵值、去重策略、异常阈值、不填补策略外置。
- 新增证据链：`cell_status.csv`（单元格级）、`duplicates.csv`（重复组）、`conversions.csv`（换算）、`outliers.csv`（异常判据）、`run_log.json`（运行日志）、`raw_inputs/`（原始快照）。
- 新增 `output_contract` 语义映射与 `contract_mapping` 记录。
- 新增内嵌表格/内嵌字典兜底（`case.json` 中直接给数据或字段定义时）。
- 新增 `docs/`：方法、边界、规则参考、字典模板、Fallback 手册。
- 新增 `examples/sample_case`：合成脏数据 + 示例输出截取 + 编码重建脚本。

### 已知问题

- 短代码列（`A1`、`B2`）可能被识别为 ID 列，影响统计表的字段列表，不影响数值清洗。
- 日期歧义（`03/04/2025`）统一按 `DD/MM/YYYY` 处理并记录，可能与该地区习惯不符。
- xlsx 合并单元格、公式（无缓存值）会读成空值并计入缺失，不猜测。
