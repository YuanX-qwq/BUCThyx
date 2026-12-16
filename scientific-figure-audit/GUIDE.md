# 使用与复现 v1

本包为文本资源。测试环境为 CPython 3.9.23、Matplotlib 3.9.4、NumPy 2.0.2、Pillow 11.3.0。SQLite 用 Python 标准库。独立环境可从 PyPI 安装 matplotlib==3.9.4 numpy==2.0.2 pillow==11.3.0。正式运行优先使用预装兼容版本。外部预览可用 Poppler。示例字体为 Matplotlib 随附的 DejaVu Sans，中文需现场检查可用字体。

## 最小示例（完全合成）
在本包目录执行 python -B selftest.py demo_run，目录必须不存在。脚本以秒为时间、毫伏为信号，构造 A 组 [3,6,5,8,9] 和 B 组 [2,3,5,4,6]，写出示例 CSV 和 SQLite 数据库，以 batch、id 为联合主键。示意输出包括 demo.png、demo.pdf、demo.txt 和 demo.json。A 面板为 10 个观测，时间 3 秒处的两个 5 mV 使用嵌套符号。B 面板均值 6.2 和 4.0，误差为跨五个时点的样本 SD，分别为 √5.7 与 √2.5，仅描述离散程度。自测故意传入错误坐标、区间、色标和缺口，均应被拒绝。示例不用于正式评测。

## 替换为现场数据
1. 默认 Skill 路径为 /skills/weekly-skill。将脚本复制到工作目录或设 PYTHONPATH。先运行 python -B source_check.py input.sqlite，再按实际名称运行 python -B source_check.py input.sqlite 表名 snapshot.csv。第二种用法对齐同名列，按 UTF-8 CSV 的原始文本比较，保留重复次数。字符串与数据库 NULL、浮点显示可能存在差异。额外列未被比较，须核实原始字段。不能用完全匹配替代科研语义检查。
2. 写 run.py，参照 selftest.py 构建对应图型。用 mpl.use("Agg") 后导入 pyplot。用 mpl.rc_context(STYLE) 控制主题。xy(ax,artist,x,y,series,kind) 支持 scatter 和 line，预期值须按绘制顺序给出，检查数值坐标和系列名；日期轴先转 Matplotlib 日期数。interval(container,x,center,lower,upper) 支持带中心点的单系列竖直误差线，输入绝对端点。matrix(image,values,limits,bar) 核对 imshow 图及关联色条。其余图型按 SKILL.md 扩展并加失败测试。
3. 调用 export(fig,folder,stem,caption,checks,dpi=300,formats=("png","pdf"))。checks 为上述函数返回的记录列表。默认写图、同名 txt 图注与 json 检查清单。保留实际工单所需格式，补齐目标文件名与元数据。PDF 文件头和字体标记只供初筛；最终渲染与字体嵌入须独立检查。示例命令为 pdffonts demo_run/demo.pdf 和 pdftoppm -singlefile -gray -r 120 -png demo_run/demo.pdf gray。无相应工具时按实际可用渲染器处理，说明限制。升级库或修改样式后重新运行自测和人工缩放检查。
