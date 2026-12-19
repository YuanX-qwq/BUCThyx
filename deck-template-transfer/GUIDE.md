# 迁移工具 v2

使用 Python 3.10+ 和 python-pptx 1.0.2，真实预览依赖 LibreOffice 或现场授权的 Office 渲染器，以及 Poppler 的 pdftotext、pdftoppm、pdffonts。评测时复制本目录文本到 /app/work 并在工作区执行。无需联网。不要上传下述示例成品。

## 从真实文件开始

1. 分别运行 python audit.py T.pptx target.json 和 python audit.py S.pptx source.json。定位目标版式的 part 与 slots，查原页对象的 id、文字、表格、备注。组内坐标是局部坐标。图表数据还需遍历 chart.series、categories 以及内嵌工作簿，核实缓存与科学来源。
2. 先写 plan.json，对照任务书逐页填入，格式见下方。若模板有样页，只有在确定它们允许被全部替换时才置 replace_samples 为 true。必须保留模板页时改写 adapt.py 的 remove_samples 与插入顺序，不能擅删。
3. python adapt.py T.pptx plan.json run1 S.pptx 生成 run1/presentation.pptx 和 run1/audit.json。新建任务可以省去最后的原稿参数。每次用新目录。对照 unmapped_review 中每个原对象逐条说明去向；空槽、母版重复装饰也要核实。处理 issues，再按要求生成面向评审的页级差异、时间计划和来源记录。
4. python proof.py T.pptx plan.json run1/presentation.pptx render 调用 LibreOffice，生成同名 PDF、proof-*.png 和 presentation.proof.json。若已有从该成品导出的真实 PDF，末参改为其路径。省略末参只查 PPTX 结构。核对 render_checked 和 issues，并打开全部渲染页。遇到无法抽取的符号或文字转曲时标记人工复核。报告中注明实际软件。不得将结构检查视作放映验证。

## 最小调用示例（虚构）
运行 python -B selftest.py sandbox，在不存在的目录建宽屏源稿、4:3 模板与两页迁移计划，示意输出为 sandbox/work/presentation.pptx 和 audit.json。实际测试数据为两个模拟时间 12 ms 与 9 ms，测试单独创建的 changed.pptx 含故意改错的图表，不得交作正稿。以下仅演示一个幻灯片的计划格式，版式路径和 idx 必须以实际清单为准。

```json
{"count":1,"seconds":40,"slides":[{"page":1,"seconds":40,"layout":"/ppt/slideLayouts/slideLayout2.xml","claim":"A 耗时 12 ms","evidence":["示例表 2，第 1 行"],"must":["12 ms"],"avoid":["12 s"],"cite":"表 2","notes":"请看表 2 的第一行。这是单次记录，不能推断总体。","items":[{"idx":0,"text":"A 耗时 12 ms"},{"idx":1,"text":"单次观测，仅作示例"}]}]}
```

每个 item 指定 idx 或 box（左、上、宽、高，画布比例）。优先用 idx。文字默认继承模板，可用 level、pt 明确层级与字号。from 为 [从1开始的原页号,对象ID]。文本可直接引用原对象，若改写须给 text 和 reason。图像 kind=image，用 from 或相对计划文件的 file，按图框完整等比放入。表格 kind=table，用 from 或二维 cells。图表 kind=chart，用 chart_type（如 COLUMN_CLUSTERED）、categories、series（名称和数值数组对的列表）、unit，实际数据核对后录入，图形为带工作簿的可编辑原生图。媒体、表和图表默认使用槽位几何并替换空槽，若工单要求这些对象也保留占位符身份，改用兼容占位符的 insert_picture、insert_chart 或 insert_table，重新检查裁剪和尺寸。
 
局限包括复杂动画、原图裁切、合并单元格、混合字体、数学公式、内嵌链接和组合图。对这些对象按工单在工作副本中扩展，禁止静默丢失。替换为纯文本会舍弃分段样式，需恢复科学上下标及链接。PDF 字符串核验不保证布局没有遮挡。维护时同步更新字段映射和 selftest.py，并用真实渲染验证。
