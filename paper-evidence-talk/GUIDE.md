# 复跑手册 v2

将本目录的 Python 文件复制到 /app/work，运行 python -B，避免污染输入目录。推荐 Python 3.10+ 和 python-pptx 1.0.2（独立复现可从 PyPI 安装）。PDF 提取与预览用 Poppler 的 pdftotext、pdftoppm、pdffonts；实际导出用 LibreOffice 或已授权 Office。评测优先使用现有工具。

## 从原文到成品
1. python evidence.py index index.json paper.pdf supplement.pdf 。文件按实增减，也支持 UTF-8 TXT、MD、CSV、TSV、JSON。按 PDF 物理页从 1 编号，保留原文、哈希和可能的图表题名。对扫描、多栏、数学及跨页表另查页面图像。若提取不可用，按页人工核实或 OCR，留原文件哈希、页号、区域、核验状态和带换页符的转录副本；不能谎称自动匹配。
2. python audit.py template.pptx inventory.json 。按 layouts 的 part 选版式，slots 为 idx、类型和位置尺寸（EMU）。从全文与工单独立建立 plan.json，语法见下。不要用成品反向编造预期值。
3. python adapt.py template.pptx plan.json run1 。生成可编辑 presentation.pptx 和 audit.json。若使用已有源稿可末尾追加起始稿路径。模板自带样页时先判断能否全部替换，允许才在计划根层加 replace_samples 为 true。保留特定页时改写 remove_samples 与插页逻辑。检查 issues 和未映射对象。
4. python evidence.py check plan.json run1/presentation.pptx mapping.json 。核对引用、原文、数值绑定和计算，查 uncited_pages_review，另对所有没有进入映射的整份材料登记原因。引用页不等于使用全文，逐节说明取舍。仅自动核验可读文本和显式绑定，视觉证据、语境及因果强度必须另核。
5. python proof.py template.pptx plan.json run1/presentation.pptx render 。以独立 LibreOffice 配置导出同名 PDF，并产出逐页 PNG 和 presentation.proof.json。已有同版实际导出 PDF 时将 render 替换为 PDF 路径。省略末参仅做结构检查。逐条修复 issues 或记录真实未决问题，检查 render_checked，最终打开预览。工作文件不要混入只允许正式成果的目录。

## 最小调用示例（合成）
在脚本目录运行 python -B selftest.py demo，使用新目录。脚本创建两页带换页符的虚构短文和模板，生成 3 页、60 秒演示以及映射。示意输出为 demo/work/presentation.pptx 和 demo/mapping.json。测试故意生成的 wrong 文件只为负例。可选第二参数为内容与示例相同的两页 PDF。自测不自动调用 Office。

以下单页计划仅说明结构。假设 paper.txt 实际含有 “Table 1. Run A: 12 ms”。
```json
{"count":1,"seconds":20,"slides":[{"page":1,"role":"result","claim":"A 用时 12 ms","layout":"/ppt/slideLayouts/slideLayout2.xml","seconds":20,"must":["12 ms"],"avoid":["12 s"],"notes":"见表 1，这是单次测量，无法推出稳定优势。","evidence":[{"file":"paper.txt","page":1,"locator":"Table 1","quote":"Run A: 12 ms","visible":["12 ms"],"cite":"表 1"}],"items":[{"idx":0,"text":"A 用时 12 ms"},{"idx":1,"text":"单次观测，变异程度未知"}]}]}
```

- file 相对计划文件。locator 和 quote 为原页可检索的精确短片段，cite 为页内或备注的短定位。每个证据可指定 sha256、印刷页、面板、行列与限定条件。visible 查正文或表格。数值证据可加 bindings 数组，例如 [{"value":"12","table":[0,1,1],"chart":[0,0,0],"category":"A","series":"Time"}]。零基索引依次是表序/行/列或图序/系列/数据点。数值与单位要同时核实。仅适合单绘图区分类图。
- 页面可含 derived 数组，例如 [{"op":"difference","args":["12","9"],"digits":0,"suffix":" ms"}]。用十进制复算并查找显示结果；还支持 ratio 和 percent_change，后者以第二项为基线，禁止零分母。特殊舍入、有效位和数值转换按任务改写。自动核对只能发现部分错误，需另核单位、方向和操作数是否来自同一条件。
- items 按 idx 放入实际占位符，或用 box=[左,上,宽,高] 画布比例。默认 text，pt、level 可选。kind=image 用相对路径 file，图片完整等比放入。table 用二维 cells。chart 用 chart_type、categories、series（名称和值数组对）、unit、axis_min、axis_max。柱形通常从零起，图表不截轴。图片和表图默认复用槽位几何，若必须保留非文字占位符身份则改用适配的 insert_* 并核对裁切。科学上下标、复杂公式、组合图、主题例外要扩展工作副本，不能直接扁平化整页。
- 更改计划、库版本或模板后用新目录重跑。可用 audit.py 单独检查成品，第三参数仅传计划中的 slides 数组。
