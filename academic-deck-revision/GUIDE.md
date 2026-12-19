# 生成与编辑 v2

Python 3.10+、python-pptx 1.0.2（PyPI）。工作区复制入口同目录的脚本即可，路径通常为 /skills/weekly-skill。真实渲染用 LibreOffice 和 Poppler 或授权 Office 软件。案例文件只读，先在 /app/work 运行。示例是虚构接口，不代表正式材料。

## 先读工单再选择执行路径
执行 python audit.py T.pptx target.json 及 python audit.py S.pptx source.json。T 是目标模板，S 是真实原稿。以清单的 layouts.part 和 slots 找实际版式、占位符 idx 和几何尺寸。原稿中用页号和 shape_id 联合定位。另读取图表系列与内嵌数据、图片、公式、母版标识和备注。把工单的每项编辑对应到可验证的输入和预期结果。

### 新建或强制换模板
运行 python adapt.py T.pptx plan.json v1，若要迁移原稿则末尾追加 S.pptx。输出 v1/presentation.pptx、audit.json。真实模板含示例页时，确认可全部替换才设置 replace_samples 为 true。指定必须保留的页不可移除，需改写 remove_samples 和插入位置。逐项处理 unmapped_review，区分空槽和未迁移内容。

最小 plan.json 示例，必须以实际版式路径和槽号替换：
```json
{"count":1,"seconds":30,"slides":[{"page":1,"layout":"/ppt/slideLayouts/slideLayout2.xml","seconds":30,"claim":"A 为 12 ms","evidence":["表 2 行 A"],"must":["12 ms"],"cite":"表 2","notes":"先读表 2 的 A 行。这里只报告一次观测。","items":[{"idx":0,"text":"A 为 12 ms"},{"idx":1,"text":"一次观测，尚不能推断长期表现"}]}]}
```

每项使用 idx 或按画布比例的 box=[左,上,宽,高]。默认原生文本，支持 pt、level。from=[从1开始的源页号,对象ID] 可取原文、图片或表格。若改写，另给 text 和 reason。kind=image 用 from 或计划文件旁的 file，等比完整置入。table 用二维 cells 或 from。chart 用 chart_type、categories、series（名称和值数组对）、unit，按要求设置 axis_min 和 axis_max。柱形图通常使用零基线，负值和误差线不得被截；比较版本时锁定合理的相同轴域。表图和图片默认以槽位几何替换空槽，要求保留占位符身份时改用相应 insert_* 方法并复核裁剪。脚本不自动迁移复杂图表、动画、超链接、合并单元格或科学公式。

### 同页序局部编辑
运行 python edit.py S.pptx edit.json v2，输出 presentation.pptx 和 edit-log.json。顶层结构同 plan.json，每页仍要有 page、seconds、evidence 和最终 notes。未改页不传 edits。改备注同时提供 notes_reason。items 中至少枚举该页全部预期图表及其最终值，供 proof.py 独立核验。每个编辑项要求精确旧值、依据和原因，例如：
```json
{"id":5,"old":"9 ms","new":"10 ms","reason":"按修订表更新","source":"表 2 行 B"}
```
表格加 cell=[零基行,零基列]。单图层分类图加 kind=chart，old 和 new 均为含 categories、series 的对象，以 edit.series() 读取原值。相同片段多次出现时脚本拒绝盲改。跨 run 新字使用首个命中 run 的样式，复杂混排须复核。若要增删页、重排、改图或编辑公式，按任务扩展工作副本并建立源页→目标页映射，不可将原稿丢弃。指纹检查覆盖叶对象 XML、常见图片、图表和关联数据，不保证动画或组容器变换完全一致。

### 实际渲染与复查
运行 python proof.py T.pptx plan.json v1/presentation.pptx render，或替换为对应编辑计划和输出。末参 render 使用独立 LibreOffice 配置导出 PDF；也可传从同一最终稿实际导出的 PDF 路径。Poppler 的 pdftotext、pdftoppm 用于逐页比对和输出 PNG，pdffonts 用于记录字体。省略末参只查结构。检查 presentation.proof.json 的 issues 和 render_checked。实际打开预览复核，尤其公式、截轴、图例与单位。PDF 文本抽取异常须对照画面；不能用结构检查证明视觉合格。

### 最小自测
执行 python -B selftest.py sandbox，使用新的目录名。示意结果为 work 中的两页模拟演示和 revised 中的修订版，原生表格及图表的 B 从 9 变 10，标题差值从 3 变 2，备注同步，第一页不变。changed.pptx、invalid.json 和 bad.json 是故意构造的反例。此命令不调用 Office，实际导出按上节另做。维护时每次更改编辑策略需重跑以上检查。
