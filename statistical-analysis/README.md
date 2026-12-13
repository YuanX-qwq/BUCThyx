# statistical-analysis

研究统计分析与结果解读 Skill：读脏表、按设计与诊断选检验、给效应量与区间、把结论翻译成科研人员
能判断的表述。纯 Python 3 标准库，一条命令从 `/input` 到 `/app/output`。

```bash
python3 scripts/analyze.py --input examples/sample_case/input --output /tmp/out
python3 scripts/analyze.py --verify --output /tmp/out
```

## 它解决什么

科研表格的统计判断链条很长：缺失与哨兵码、重复记录、单位混写、异常值、分组与配对结构、正态性与方差
齐性、多重比较、效应量与区间、结论的实际意义。任何一步走偏，都会得到一个"看起来专业但站不住"的 p 值。
这个 Skill 把每一步做成可复核的动作：改动有记录，选择有理由，区间有含义，边界有声明。

## 目录

```
SKILL.md                      Agent 入口：何时用、一条命令、决策表、输出、边界
SUBMISSION.md                 提交说明（好任务 / 好作品 / 好效果，含对照数据）
scripts/analyze.py            CLI、输入发现、建表连接、编排、产物落盘、--verify
scripts/cells.py              单元格解析：编码、单位、千分位、小数逗号、缺失与哨兵
scripts/statlib.py            分布函数、描述统计、D'Agostino-Pearson、Levene
scripts/statlib_tests.py      检验、效应量、bootstrap、Hodges-Lehmann、OLS
scripts/pipeline.py           清洗、假设检验、检验选择、相关、回归、敏感性
scripts/report.py             SVG 图、Markdown 报告、result.json、质量自检
scripts/crosscheck.py         与 SciPy 的离线数值对照（仅验证用）
rules/analysis_rules.json     α、阈值、bootstrap 次数、seed
docs/method.md                公式与实现口径
docs/decisions.md             检验选择决策表 + 真实运行日志
docs/contract.md              output_contract 映射、result.json schema、字典格式
docs/limits.md                统计边界、失败模式、拒绝做的事
docs/evidence.md              A/B 对照、SciPy 对照、夹具矩阵、确定性
docs/crosscheck-report.txt    对照原始输出
examples/sample_case/         合成脏表示例（非正式案例结果）
```

## 三个保证

1. **不猜**：缺失不填补、异常值不删除（只标记并做敏感性）、看到 p 值不换检验、未计算的合同字段写
   `not_produced` 而不是编一个数。
2. **可复核**：每个检验带方法、统计量、df、n、假设诊断与选择理由；每个效应量带 95% 区间；每个改动
   带原值、动作与原因；`--verify` 从清洗表重算并与 `result.json` 比对。
3. **有边界**：n<8 不谈正态性，n<3 不做检验，混合单位列排除，生存分析/混合模型/因果推断明确写
   "超出范围"。

## 自测

```bash
python3 scripts/analyze.py --input examples/sample_case/input --output /tmp/demo
python3 scripts/analyze.py --verify --output /tmp/demo
python3 scripts/crosscheck.py --reps 30        # 需要 scipy，仅用于验证
```

示例输入 152 行 → 150 行（2 条重复），4 个结局变量，3 组比较，4 张 SVG，全部自检 PASS。

同步自 Bohrium 挑战「统计分析与结果解读」（challenge-c0e1e220）的提交包。文本类文件，无二进制数据。
