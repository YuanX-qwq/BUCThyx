# HYX

本仓库用于存放 AI/科研工具作品。

## statistical-analysis

研究统计分析与结果解读 Skill：从脏表到可复核的统计报告——分词元解析（千分位/小数逗号/单位/`<LOD`/哨兵）、去重与主键冲突登记、逐组正态性（D'Agostino-Pearson）与方差齐性（Brown-Forsythe Levene）、按设计与诊断选检验（Welch/Student/配对 t、Mann-Whitney、Wilcoxon、ANOVA/Welch ANOVA、Kruskal-Wallis、χ²/Yates、Fisher）、效应量（Hedges g、η²/ω²、ε²、rank-biserial、Cramér's V、R²）与 95% 区间、Holm 多重比较、异常值敏感性重跑、SVG 图表与 14 节报告；缺失不填补、异常值只标记、看到 p 值不换检验、未计算的合同字段写 `not_produced`。

- 入口：[statistical-analysis/SKILL.md](statistical-analysis/SKILL.md)
- 引擎：[statistical-analysis/scripts/analyze.py](statistical-analysis/scripts/analyze.py)（纯标准库，`--verify` 从清洗表重算复核）
- 方法：[statistical-analysis/docs/method.md](statistical-analysis/docs/method.md)｜决策表：[docs/decisions.md](statistical-analysis/docs/decisions.md)｜边界：[docs/limits.md](statistical-analysis/docs/limits.md)
- 最小示例：[statistical-analysis/examples/sample_case/](statistical-analysis/examples/sample_case/)（合成脏数据，非正式案例结果）
- 本地对照：同一份脏表，朴素基线 101/152 行、把 setosa 的 PetalLength 均值算成 −18.11 并判「不显著」（p=0.26）；本作品 150/152 行、p<1e-16、η²=0.970 [0.963, 0.977]
- 数值对照：与 SciPy 逐项比较 30 轮，全部误差 < 2e-6（[docs/crosscheck-report.txt](statistical-analysis/docs/crosscheck-report.txt)）
- 自测：`python3 statistical-analysis/scripts/analyze.py --input statistical-analysis/examples/sample_case/input --output /tmp/sa && python3 statistical-analysis/scripts/analyze.py --verify --output /tmp/sa`

同步自 Bohrium 挑战「统计分析与结果解读」（challenge-c0e1e220）的提交包。

## research-data-cleaning

科研表格数据清洗与质量报告 Skill：按数据字典与清洗工单处理缺失值（空/NA、NM、ND、`<LOD`、`-999` 哨兵、无效文本，一律不填补）、异常值（物理上下限 + 稳健 MAD，只标记不改写）、重复记录（真实主键 + 大小写/空格/单位写法规范化，同键冲突不平均）、格式与单位（编码嗅探、分隔符、千分位、小数逗号、全角数字、科学计数法、同量纲换算，保留有效位且可逆），并产出与结果表逐项对账的数据质量报告；每个被改动/标记的单元格都留有「原值 → 规范值 → 原因 → 动作」记录。

- 入口：[research-data-cleaning/SKILL.md](research-data-cleaning/SKILL.md)
- 引擎：[research-data-cleaning/scripts/clean.py](research-data-cleaning/scripts/clean.py)（纯标准库，`--verify` 独立复核）
- 方法：[research-data-cleaning/docs/method.md](research-data-cleaning/docs/method.md)
- 最小示例：[research-data-cleaning/examples/sample_case/](research-data-cleaning/examples/sample_case/)（合成脏数据，非正式案例结果）
- 本地对照：朴素做法 11 处值错误 / 7 处缺失误填 / 3 行重复残留 → 本作品 0 / 0 / 0，8 项一致性自检全 PASS
- 自测：`python3 research-data-cleaning/scripts/clean.py --input research-data-cleaning/examples/sample_case/input --output /tmp/rdc && python3 research-data-cleaning/scripts/clean.py --verify --output /tmp/rdc`

同步自 Bohrium 挑战「科研数据清洗与处理」（challenge-a0e888fa）的提交包。

## litkg-builder

证据绑定的文献知识图谱 Skill：从多篇论文材料建图，每个节点/边都带 `source_id` + JATS 段落 ID + 原文短引；跨篇按规则区分"合并 / 不合并"（通用方法可合并，材料样品/数据集/指标/条件不合并），跨篇数值冲突保留不合并不取均值；内置 11 类受控关系、K001–K012 质检、≥3 条可执行查询、JSON/CSV/GraphML/Cypher/HTML 导出，以及 Agent 补关系时的引文定位强校验。

- 入口：[litkg-builder/SKILL.md](litkg-builder/SKILL.md)
- 词表：[litkg-builder/vocab/](litkg-builder/vocab/)（10 类实体 / 11 类关系）
- Schema：[litkg-builder/schemas/kg.schema.json](litkg-builder/schemas/kg.schema.json)
- 合成示例产物：[litkg-builder/examples/output/](litkg-builder/examples/output/)（合成语料，非正式案例结果）
- 自测：`python3 litkg-builder/tests/selftest.py`（32 项）

同步自 Bohrium 挑战「阅读15｜文献知识图谱构建」（product-arena-10-760d1a0b）的提交包。

## nanopub-claims

断言级 Nanopublication 抽取 Skill：把论文段落拆成单一可判断真假的断言（主体–受控关系–客体 + 条件限定），为每条断言绑定最小充分证据（逐字引文 + 页码 + 段落 id + 字符偏移），记录论文/作者/年份/版本/标识符来源，跑 Q001–Q013 机械质检，导出 JSON / CSV / TriG 三态可机读结构。

- 入口：[nanopub-claims/SKILL.md](nanopub-claims/SKILL.md)
- 字段字典：[nanopub-claims/FIELD_DICTIONARY.md](nanopub-claims/FIELD_DICTIONARY.md)
- 方法与判据：[nanopub-claims/METHODS.md](nanopub-claims/METHODS.md)
- 20 条断言示例：[nanopub-claims/examples/](nanopub-claims/examples/)（合成示例，非正式案例结果）
- 自测：`python3 nanopub-claims/tests/selftest.py --workdir /tmp/nanopub-selftest`（31 项）

同步自 Bohrium 挑战「阅读14｜Nanopublication」（product-arena-09-0e8befd4）的提交包。

## grounded-paper-translator

科研文献英译中 Skill：把 PDF/文本切成带页码锚点的段落，先抽术语并锁定译名，再逐段翻译，最后用脚本机械核验数字、单位、引用、图表编号、公式符号、否定与限定是否保留，输出段落级双语对照与可复核的 `result.json`。

- 入口：[grounded-paper-translator/SKILL.md](grounded-paper-translator/SKILL.md)
- 方法：[grounded-paper-translator/METHOD.md](grounded-paper-translator/METHOD.md)
- 运行示例：[grounded-paper-translator/examples/](grounded-paper-translator/examples/)
- 真实论文运行产物：[grounded-paper-translator/demo/](grounded-paper-translator/demo/)（arXiv:1605.01735v1，43 段双语对照，核验 0 FAIL）
- 自测：`python3 grounded-paper-translator/tests/selftest.py --workdir /tmp/translate-selftest`

同步自 Bohrium 挑战「阅读03｜文献翻译」（product-arena-01-5a9928c1）的提交包。

## pdf-literature-parser

科研 PDF 文献解析 Skill：把论文 PDF 解析成带证据锚点的结构化模型（多栏阅读顺序、章节层级、表格网格、公式编号、参考文献、OCR 回退），并据此完成解析/翻译/问答/提取/核验/知识结构化任务。

- 入口：[pdf-literature-parser/SKILL.md](pdf-literature-parser/SKILL.md)
- 方法：[pdf-literature-parser/METHOD.md](pdf-literature-parser/METHOD.md)
- 自测：python3 pdf-literature-parser/tests/selftest.py --workdir /tmp/litparse-selftest

同步自 Bohrium 挑战「阅读01｜文献文档解析」（product-arena-08-3027d350）的提交包。

## academic-language-polishing

学术语言润色 Skill：改语言层不改结论层，逐句记录原文/改文/类型/理由，并用脚本机械验证数字、单位、引用、图表指向、否定、限定强度、条件与量词未被改坏。

- 入口：[academic-language-polishing/SKILL.md](academic-language-polishing/SKILL.md)
- 检查脚本：[academic-language-polishing/scripts/polish_check.py](academic-language-polishing/scripts/polish_check.py)
- 自测：python3 academic-language-polishing/tests/selftest.py（24 项）

同步自 Bohrium 挑战「写作02｜学术语言润色」（product-arena-02-7051d92d）的提交包。
## reference-citation-management

参考文献与引用管理 Skill：多格式解析（BibTeX/RIS/EndNote/CNKI）、编号连锁更新、五条判据的可解释去重、GB/T 7714-2015 与 APA 渲染、DOI 形态与占位题名核验、逐句论断—文献匹配（strong/weak/mismatch/dangling）。

- 入口：[reference-citation-management/SKILL.md](reference-citation-management/SKILL.md)
- 核心脚本：[reference-citation-management/scripts/cite.py](reference-citation-management/scripts/cite.py)
- 自测：python3 reference-citation-management/tests/selftest.py（28 项）

同步自 Bohrium 挑战「写作04｜参考文献与引用管理」（product-arena-03-429cc14d）的提交包。
## intro-related-work-writing

引言与相关工作写作 Skill：把文献库变成按问题/方法/评价三维分组、带结论-条件-局限的比较表，仅在 ≥2 条已引工作共享局限时推导研究空白，贡献逐条绑定 fig/tab/res 编号，并审计引用覆盖（无引用事实句、关键与近期工作缺失、库外键）。

- 入口：[intro-related-work-writing/SKILL.md](intro-related-work-writing/SKILL.md)
- 引擎：[intro-related-work-writing/scripts/introkit.py](intro-related-work-writing/scripts/introkit.py)
- 自测：python3 intro-related-work-writing/tests/selftest.py（31 项）

同步自 Bohrium 挑战「写作08｜引言与相关工作写作」（product-arena-04-4b82ad21）的提交包。

## bohrium/product-arena-08-pdf-structure

科研 PDF 结构化解析 Skill（`scientific-pdf-structure`）：按版面而非文本流读论文——x 投影找栏间空白、全宽元素切 band、band 内按（列, y, x）排序，页眉页脚按「跨页重复 / 页码模式」判定后移入 `decorations` 保留不删；表格用 `find_tables()` 重建网格并还原 rowspan/colspan 与跨页续表；章节按编号深度建树；公式按堆叠行分组保留编号；扫描页走 OCR，无引擎则标 `source: none` 而不猜字。每个块带 `page + bbox + section + band + source`，Markdown 逐块附 `[pN bID §section]` 锚点。

- 入口：[bohrium/product-arena-08-pdf-structure/SKILL.md](bohrium/product-arena-08-pdf-structure/SKILL.md)
- 用法与实测：[README.md](bohrium/product-arena-08-pdf-structure/README.md)（ResNet / DDPM / Llama 2 三篇真实论文的覆盖率、顺序违规、字符丢失、结构与表图公式计数）
- 方法说明：[reference/reading-order.md](bohrium/product-arena-08-pdf-structure/reference/reading-order.md)、[reference/tables.md](bohrium/product-arena-08-pdf-structure/reference/tables.md)、[reference/evidence.md](bohrium/product-arena-08-pdf-structure/reference/evidence.md)
- 调用示例：[examples/walkthrough.md](bohrium/product-arena-08-pdf-structure/examples/walkthrough.md)（合成示例，非正式案例结果）
- 运行证据：[execution/](bohrium/product-arena-08-pdf-structure/execution/)、[trace/trace.jsonl](bohrium/product-arena-08-pdf-structure/trace/trace.jsonl)
- 自测：`python3 bohrium/product-arena-08-pdf-structure/tools/batch_check.py out.csv a.pdf b.pdf`

同步自 Bohrium 挑战「阅读01｜文献文档解析」（product-arena-08-3027d350）的提交包；与上方 `pdf-literature-parser` 同题、不同实现。