# research-data-cleaning

科研表格数据清洗与质量报告 Skill：按数据字典与清洗工单，把"仪器导出/公开汇总表转录"清洗成可直接支撑下游统计、且能逐单元格复核的表。

处理五类问题：缺失值分级（空/NA、NM、ND、`<LOD`、`-999` 哨兵、无效文本，一律不填补）、异常值（物理上下限 + 稳健 MAD，只标记不改写）、重复记录（真实主键 + 大小写/空格/单位写法规范化，同键冲突不平均）、格式与单位（编码嗅探、分隔符、千分位、小数逗号、全角数字、科学计数法、同量纲单位换算）、质量报告（报告数字从结果表重算并逐项对账）。

- 入口与调用方式：[SKILL.md](SKILL.md)
- 作品说明（好任务/好作品/好效果、本地对照）：[SUBMISSION.md](SUBMISSION.md)
- 引擎：[scripts/clean.py](scripts/clean.py)（纯标准库，`--verify` 可独立复核）
- 外置规则：[rules/default_rules.json](rules/default_rules.json)
- 方法依据：[docs/method.md](docs/method.md)｜边界与限制：[docs/limits.md](docs/limits.md)｜失败降级：[docs/FALLBACK.md](docs/FALLBACK.md)
- 最小示例（合成脏数据，非正式案例结果）：[examples/sample_case/](examples/sample_case/)

```bash
python3 research-data-cleaning/scripts/clean.py --input /input --output /app/output
python3 research-data-cleaning/scripts/clean.py --verify --output /app/output
```

同步自 Bohrium 挑战「科研数据清洗与处理」（challenge-a0e888fa）的提交包。
