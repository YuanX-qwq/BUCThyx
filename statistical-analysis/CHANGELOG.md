# Changelog

## 1.0.0

首个完整版本。

- 单元格解析：编码嗅探（UTF-8-SIG / UTF-8 / GB18030），千分位、小数逗号、全角数字、科学计数法、
  单位前后缀、`<LOD`、`NA/ND/n.d./NM/--` 与 `-999` 类哨兵；单字母单位前缀（`s`、`m`）已从规则中移除，
  避免把 `S001` 解析成 1.0。
- 描述统计：n、缺失、删失、均值、SD、SE、CV、中位数、四分位、极值、偏度、峰度、均值与中位数的 95% 区间。
- 正态性由手写 Shapiro-Wilk 改为 D'Agostino-Pearson K²：手写 W 与参考实现差到小数点后第二位，
  在 α 附近会翻转判断；K² 与 `scipy.stats.normaltest` 对齐到 4e-16，并在报告中写明替换。
- 检验：Welch/Student/配对 t、Mann-Whitney（并列校正 + 连续性校正）、Wilcoxon 符号秩、单因素与
  Welch ANOVA、Kruskal-Wallis、χ²（2×2 用 Yates）、Fisher 精确、Pearson/Spearman、单变量与多元 OLS。
- 效应量：Hedges g、Glass Δ、η²/ω²、ε²、rank-biserial、AUC、Cramér's V、R²，均带 95% 区间
  （大样本近似或 bootstrap，超出规模时给出点估计并注明）。
- 多重比较：Holm-Bonferroni，按"同一分组变量的全部结局"和"单个结局的成对比较"两个族分别校正。
- 清洗：精确去重、主键冲突保留首条并登记冲突字段、缺失六类计数、哨兵转缺失、IQR 与 MAD 双规则标记
  异常值（只标记）、同列混单位检测并整列排除。
- 输入：CSV/TSV/JSON（records、dict-of-columns、{columns,rows}、dict-of-tables）/SQLite（只读 URI）/
  XLSX（可选 openpyxl）；SQLite 多表按共享键值重叠 ≥0.8 左连接。
- 输出：`result.json`（合同映射）、14 节 `report.md`、`tests.csv`、`descriptives.csv`、
  `cleaned_*.csv`、手写 SVG 图、`quality_report.md`、`run_log.json`、`code/`。
- 自检：行数对账、无重复、缺失对账、p 值范围、区间含点估计、检验含 method/n/p、单位声明、合同映射、
  产物存在、SVG 可解析、无填补、seed 记录；失败降级为 `partial`。
- `--verify`：从写出的清洗表重算均值/中位数并与 `result.json` 比对。
- 性能：Levene 每组只算一次中位数后，20 000 行整跑 239 s → 13.1 s；Hodges-Lehmann 大样本改二分，
  不再物化 n² 个差值；bootstrap 次数随 n 自适应，超限时跳过并注明。
- 已知限制：不做生存分析、混合模型、多重填补、因果推断、样本量估算；这些在报告中明确写"超出范围"。

## 1.0.1

- 报告在无可用对比时仍输出第 5 节并写明原因，不再静默跳号。
- 混单位、空列等被排除的列在报告第 3 节点名列出（列名、类型、原因），而不是只留在 result.json。
