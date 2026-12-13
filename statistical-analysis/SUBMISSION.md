# 提交说明：研究统计分析与结果解读 Skill

## 好任务

科研表格里最常见、也最容易出错的一步不是拟合模型，而是"这张表能不能这样比、结论能说到哪一步"。
真实场景里，同一份测量表要经过缺失值、哨兵码、重复记录、单位混写、异常值、分组结构、正态性与方差
齐性、多重比较、效应量与区间这一连串判断，任何一步走偏，p 值就会给出一个看起来专业、实际站不住的
结论。这类判断目前大多靠人，Agent 直接做时最常见的失败不是算错公式，而是**不问假设就套检验**，以及
**把哨兵值、空值、重复行当成数据**。

这道题值得做，是因为它把"统计正确"拆成了可核验的动作：每个被改动的单元格有原值与原因，每个检验有
方法、假设诊断与备选方案，每个效应量有区间，每个结论有"它不是什么"的说明。做完之后，一份分析报告
可以被同行按步骤复核，而不是只能选择相信或不信。

## 好作品

一个纯 Python 标准库的 Skill，一条命令完成从脏表到报告：

```bash
python3 /skills/weekly-skill/scripts/analyze.py --input /input --output /app/output
python3 /skills/weekly-skill/scripts/analyze.py --verify --output /app/output
```

- **输入**：`/input/case.json`（任务、数据字典、`output_contract`、可内嵌表）+ 任意
  CSV/TSV/JSON/SQLite/XLSX；SQLite 多表按共享键自动左连接，避免分组变量与结局变量分居两表。
- **流程**：识别编码与表头 → 解析单元格（千分位、小数逗号、全角数字、单位前后缀、`<LOD`、`NA/ND/n.d./NM`、
  `-999` 哨兵）→ 去重与主键冲突登记 → 正态性（D'Agostino-Pearson）与方差齐性（Brown-Forsythe Levene）
  → 按设计与诊断选检验（Welch/Student/配对 t、Mann-Whitney、Wilcoxon、ANOVA、Welch ANOVA、
  Kruskal-Wallis、χ²/Yates、Fisher）→ 效应量与 95% 区间 → Holm 多重比较 → 异常值敏感性重跑 →
  图表与报告 → 自检。
- **输出**：`result.json`（含 `case_id`、全部 `output_contract` 字段与映射表）、`report.md`（14 节）、
  `tests.csv`、`descriptives.csv`、`cleaned_*.csv`、`figures/*.svg`、`quality_report.md`、
  `run_log.json`、`code/`（本次运行所用脚本副本）。
- **硬约束**：不填补缺失值（`<LOD` 保留边界并排除出均值）、不因异常值删数据（只在敏感性分析里删并
  两行并列）、不在看到 p 值后换检验、不为未计算的合同字段编造数值。n<8 不做正态性判断，n<3 不给检验，
  混合单位列直接排除并记录。
- **适用边界**：观察性数据的组间比较、相关与线性回归；不做生存分析、混合模型、因果推断、样本量估算，
  这些在报告里明确写"超出范围"而不是近似一个数。

配套文档：方法推导与公式（`docs/method.md`）、检验选择决策表与真实运行日志（`docs/decisions.md`）、
合同与结果 schema（`docs/contract.md`）、边界与失败模式（`docs/limits.md`）、对照证据
（`docs/evidence.md`）、可复制的数据字典模板（`docs/dictionary-template.json`）。

## 好效果

**与朴素基线对照**（同一份脏表：152 行、3 组、2 条重复、1 个 `-999`、1 个 `n.d.`、`5,1` 与 `3.0 cm`）。
基线是"读 CSV → 丢掉含空格的行 → 前两组 t 检验 → p<0.05 即显著"的一次性写法，脚本在
`work/dev/baseline_naive.py`：

| | 朴素基线 | 本作品 |
|-|-|-|
| 使用行数 | 101 / 152（含空格的行整行丢弃） | 150 / 152（去重 2 行，缺失按变量计） |
| `sample_id` | 被当成结局变量分析 | 识别为标识列并排除 |
| PetalLength setosa 均值 | **−18.11**（把 −999 当数据除以 n） | 1.506（哨兵转为缺失） |
| setosa vs versicolor PetalLength | p = 0.256 → **判为不显著** | p < 1e-16，η² = 0.970 [0.963, 0.977] |
| 比较的组 | 3 组只比了 2 组 | 3 组 + Holm 校正的成对比较 |
| 效应量与区间 | 无 | Hedges g / η² / ε² 均带 95% 区间 |
| 假设检验 | 无 | 逐组正态性 + Levene，记录选择理由 |
| SQLite 输入 | 读不了 | 双表自动连接（match_rate 1.0，60 行，28 个检验） |

最关键的是第四行：基线因为一个哨兵值，把这份数据里最强的组间差异判成"不显著"，方向完全反了。这正是
本作品要消除的失败模式。

**数值正确性**：与 SciPy 逐项对照（`scripts/crosscheck.py`，随机设计 30 轮），覆盖
`normaltest`、`levene(center="median")`、Welch/Student/配对 t、Mann-Whitney、Wilcoxon、Kruskal-Wallis、
单因素与 Welch ANOVA、Pearson/Spearman、χ²（含 Yates）、Fisher、OLS，全部误差 < 2e-6，多数在 1e-12
量级（原始输出见 `docs/crosscheck-report.txt`）。手写 Shapiro-Wilk 曾与参考实现差到小数点后第二位，
足以在 α 附近翻转判断，因此改用可精确复现的 D'Agostino-Pearson，并在报告中写明替换理由。

**稳健性**：9 类夹具全部跑通——脏 CSV、无分组变量的回归表、SQLite 双表、内嵌 JSON 表、空文件、
仅表头、n=2/1/全缺失的极小样本、同列混单位、GB18030 中文表头，以及 20 000 行大表（13.1 秒）。
空输入输出 `status: failed` 并附错误说明，不编造数字；19–25 项自检（行数对账、无重复、缺失对账、
p 值范围、区间包含点估计、图可解析、合同键映射、seed 记录）在正常输入上全 PASS，失败即降级为
`status: partial` 并点名。

**确定性与可复核**：固定 seed 20240101，同一输入两次运行 `result.json`（除时间戳与字节数）完全一致，
`cleaned_*.csv` 与 `tests.csv` 字节一致；`--verify` 从写出的清洗表重算均值/中位数并与 `result.json`
比对，防止"报告与实际数据脱节"。

## 诚实声明

- 本题下发时 `datasets: []`，题目页资源仅有工具名，没有可下载的原始数据；因此本地验证使用按公开
  Iris/Concrete 数据构造的**合成夹具**（人为注入重复、哨兵、单位与格式损坏），并明确标注为非正式
  案例结果，不作为答案提交。
- 提交包只含文本：脚本、规则、文档、合成示例输入与输出摘要，不含二进制数据或预置答案。
- SciPy/NumPy 仅用于离线数值对照，运行时不需要；`analyze.py` 只依赖 Python 3 标准库。
- 未在真实评分用例上运行过，实际三案例表现以平台评测为准；此处所有数字均可在本仓库复现。
