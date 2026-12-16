# 复跑指南 v1

在 Skill 目录执行，评测时通常位于 /skills/weekly-skill。使用现场兼容环境，作者测试为 CPython 3.9.23、NumPy 2.0.2、SciPy 1.13.1。独立环境可从 PyPI 安装 numpy==2.0.2 scipy==1.13.1。SQLite 工具只用标准库。没有 SciPy 时优先用已有 R 等价函数并记录参数与版本，不能虚构检验输出。

## 最小调用示例（完全虚构）
运行 python -B selftest.py。它在临时目录建 samples(id TEXT, arm TEXT, value INTEGER)，模拟两个独立组 A=[1,2,3] 与 B=[3,4,5]，并从 SQLite 查询数值。示意输出为 A−B = −2，Welch t = −2.44949，df = 4，双侧 p ≈ 0.07048，95% CI [−4.267, 0.267]。参考计算为样本方差各 1，SE = √(2/3)，t = −√6。方向为负，区间仍允许微小正差异。独立性仅为此示例的设定。脚本还会修改副本的一行以检验来源漂移。不要将示例写入正式答案。

## 在实际案例中
在工作区设置 PYTHONPATH=/skills/weekly-skill，运行以下命令，替换文件和表名。重定向输出到工作区。先清点再比较。
```
python -B /skills/weekly-skill/source_check.py data.sqlite > schema.json
python -B /skills/weekly-skill/source_check.py data.sqlite measurements snapshot.csv > comparison.json
```
第二条适用于有表头的 UTF-8 CSV，同名列按 CSV 顺序投影、保留重复次数、忽略行序。SQL NULL 不自动等同空串。exact 只表示所选列文本多重集相同。额外列、浮点显示、类型、单位、版本和行键仍需复核。数据库应为稳定的独立快照，如有 WAL 同时保留相关文件并记录一致读取时点。

将清洗后的向量传给工作区 run.py，使用方式如下。示例中的 a、b 由工单确定。
```python
from analysis_core import describe, contrast, omnibus, association, bootstrap, holm
a, b = [1,2,3], [3,4,5]
summary = describe(a)
test = contrast(a,b,kind="welch")
interval = bootstrap([a,b],lambda x,y: x.mean()-y.mean(),B=5000,seed=314159)
```

- describe 用 ddof=1 和线性分位数，均值区间为 t 区间，须核对适用性。未满足样本量时部分统计量为 None。
- contrast 的 kind 为 welch、pooled 或 paired，全部为双侧。标准化分母为两组自由度加权合并 SD，Hedges g 用精确伽马修正；配对 dz 的分母为差值 SD。原始均值差区间不等于 d 的区间。
- omnibus({"组名":向量,...},kind="welch") 支持 welch 和 pooled。返回分组描述、方差诊断、总体 F 与所有成对 Welch 的单独区间、Holm p 和 Bonferroni 同时区间。只按预定比较族使用。若要求其他方法需重算。descriptive_eta2 为 SS_between/SS_total，非 Welch F 反推值。
- association(x,y) 的线性斜率为 y 对 x，Fisher 区间对应 Pearson；Spearman p 为渐近近似。bootstrap 接收返回有限标量的函数，使用百分位区间，paired=True 使用相同索引抽样。小样本、极端偏态或大量退化时另选适用方法。
- 维护时更新规则、依赖和 selftest.py 的独立期望值，运行后检查退出码。脚本只提供统计原语，数据清洗、分组和最终契约依真实任务生成。
