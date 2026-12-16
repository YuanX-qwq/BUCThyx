# 清洗工具 v1.0

使用 CPython 3.10 以上版本，无第三方依赖。脚本与配置来自本包。适合可在内存中容纳的矩形 CSV，每行一个指标观测。大表先按规范化科学键分区，所有相同键必须落在同区，保留全局行号，按组汇总并重算全局率。多工作表和数据库需要先按 SKILL.md 写现场适配器。

## 最小示例（虚构数据）
将以下内容按 UTF-8 保存为 raw.csv，使用同目录 example.json。示例字典 §1 规定样本号忽略首尾空白和大小写，样本号与指标构成主键，有效等价记录保留首次出现者，冲突隔离。§2 指标 C 取闭区间 0 至 20 mg/L，ug/L 乘 0.001，微符号有两种写法，ND 表示未检出，-999 为缺失。

```csv
sample,metric,value,unit
 01A,C,1.50,mg/L
01a,C,1500,μg/L
02,C,0,mg/L
03,C,ND,mg/L
```

```
python -B clean.py raw.csv example.json run1
python -B verify.py raw.csv example.json run1
python -B selftest.py
```

示意输出为 accepted 2、duplicate 1、missing 1。run1/clean.csv 含 01a 的 1.50 和 02 的 0。ledger.jsonl 每条含逻辑序号 record（从 1 开始）、终止物理行 line_end、raw、canonical、key、events 和 status。quality.json 按字段给出事件计数、空白和主判缺失率，分母为输入记录数。事件计数不等同于受影响的唯一样本数。verify.py 独立回读输入、账本、成品和报告，核对哈希、事件链、键、分组和计数；不能判定字典是否解读正确。

## 规则接口
复制 example.json 后替换所有虚构依据。encoding 默认为 utf-8-sig，delimiter 默认为逗号。key 为有序主键列数组且须包括 metric 指向的指标列。value、unit 分别指向数值和单位列。compare 默认比较除数值外全部规范化字段；若有来源行号等追溯列，显式指定参与等价判定的业务列。数值用 Decimal 精确比较，单位单独比较。missing_keys 按列列出无效键。normalize 中每列依次执行 strip、精确 aliases、casefold，限有依据的文本字段。

metrics 按规范化指标值索引。每项给出 basis、target、units、missing，可选 min、max、min_exclusive、max_exclusive、integer、decimal_comma。每个允许单位提供字符串 scale 和可选 offset，目标值等于原值乘 scale 加 offset。目标单位也应显式列出。对未识别的单位、非法数值、删失和越界记录停止该条处理，保留首个主要原因。规则未涉及的附加字段原样传递，不能以此宣称已检查全部字段。需要并发问题清单时扩展为多标记。程序不自动修复损坏行、推定未知单位、推断重复来源优先级或将算法判断当作出版原值。维护时同步更新规则版本、逆算测试及报告口径。
