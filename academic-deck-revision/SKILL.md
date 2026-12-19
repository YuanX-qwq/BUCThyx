---
name: academic-deck-revision
description: 按科研工单生成或局部编辑可编辑学术 PPT，绑定论文证据和图表，保留非目标对象，交付讲稿、逐页差异和真实 PDF。
---

# 工单驱动的学术演示修订

## 先交付可打开的完整初稿，再迭代
先读执行环境、真实输入和 GUIDE.md。依现场工单选择路径：生成或强制迁移用 adapt.py，保留页序的局部编辑用 edit.py，收尾用 proof.py。先做独立页级基准再生成。计划字段包括每页叙事角色、主张、来源、预期文字、图号、数据、秒数、讲稿、限制和修改依据。向 audit.py 单独传入的可选计划是 slides 数组，向其余脚本传完整对象。不要把示例文字写入正式成果。工具不适用时改工作区副本并执行，不能只交方案。
必须交付 /app/output/presentation.pptx、由该版本实际导出的 PDF、计划与来源时间变更记录、/app/output/result.json。现场契约优先。每页 content_map 回链 claim、source_file、locator、原始证据、改写、图表对象和讲稿；记录受众、时长、全材料覆盖与不确定性。compliance_checks 写出要求值、实测值、证据路径和判定。exceptions 中区分材料缺失、不可判定与执行失败。每次改动后重导 PDF，禁止沿用旧预览。

## 先确定编辑范围
按下方执行环境要求读原件，尤其 material.json、artifacts/slide-workorder.json、target-template.pptx、starting-deck.pptx。先确认 mode 和指令优先级。建立任务矩阵，每行含工单原句、作用页与对象、允许变化、必须保留、验收证据。把精确总页数、语言、时长、受众、原始材料覆盖和不确定性规则列为硬约束。不要把公开示例当成正式输入。

运行 audit 分别记录原稿和模板，在工作区保存不可变 v0。渲染原稿为对照。对所有原始页面、论文全文、附录和表格逐项登记来源；PDF 用 pdftotext -layout 及按页渲染核对。给每条数字绑定原表行列、单位、样本、基线和统计定义，给定性结论标出章节、原句和限定条件。区分文献引用、作者发现、假说和缺失证据。原稿和论文冲突时保留两处定位，依工单裁决，不能默改受保护项。

## 制作
- 新建模式从目标模板实例化 Presentation，按所有母版中实际布局挑选标题、对照、图文和结论页，沿用主题及页脚。填原有示例页或在副本清理演示样页后 slides.add_slide(layout)，通过 placeholders[idx] 写入。按问题、方法、证据、限制和结论设计顺序。每页只承担一个可复述主张，正文留最必要的条件与结论。综述按争议组织，实验保留对照，理论标明假设和适用域。
- 编辑模式先加载真实原稿副本。以页标识、shape_id、文字上下文三重定位。局部修改优先定位 paragraph.runs，跨 run 替换时保留前后格式、超链接和上下标，禁止全文无差别替换。保留已有备注和未指定页。工单要求换模板时，从目标包按源页映射重建，复制原生对象和媒体关系，保留每个原对象的去向。变更页序须同步目录、交叉引用、备注和页码。不可直接把源页 XML 的 rId 搬入新包。
- 压缩先删重复动机再合并相同条件，保留数值、比较对象、局限。扩写只从原件取证。换受众时为非同行补定义，为同行交代识别假设，为评审突出贡献和风险；换语言时建立术语表，逐项核对单位、缩写和图内文字。
- 可核实数据用 ChartData 绑定 series 名称、类别、数值、次序、误差、轴范围及单位，已有原生图优先 chart.replace_data。回读图表缓存与内嵌工作簿复核；不可取数的图片按比例引用原图，注明原编号和出处，不估读。大表可依指令拆分并重复表头。标题和正文保持原生可编辑。占位符不足时优先换同母版布局，不能挤占标识。
- 每页写入独立讲者备注，含转场、读图提示和问题回应，分配秒数并校验总和。先写 plan.json，逐页给出主张、必备事实、禁错项、来源、layout、seconds 和备注要求，示例见末尾。

## 复查与回滚
执行 audit 检查成品。把脚本所在目录加入 sys.path 后调用 from audit import inspect, changes，再取 changes(inspect("v0.pptx"),inspect("v1.pptx"))。适用于顺序未变的原地编辑；重排时先按来源页映射对齐两份清单。另核查图片哈希、图表数据、关系、样式与渲染差异。对照允许变更表，将未授权修改从上个良好版本恢复，重放目标修改。逐页记录源页→新页、对象、前后值、原因、证据、复核结果、回退文件和耗时，未改页也标明。每轮保留工作区快照。
交付 /app/output/presentation.pptx、由它实际导出的 PDF、计划和证据时间变更记录。示例契约含 case_id、status、editable_source、export_artifact、content_map、compliance_checks、exceptions，正式输出以现场契约为准。

## 执行环境和交付
先读 /input/case.json、task.md、全部原件及 output_contract；以本案指定字段、语言、软件、页数（封面是否计入）、时长、受众和路径为准。只读输入，在 /app/work 写可重跑脚本和中间件，成品放 /app/output。用本地工具，禁止把材料外传。先保存完整可打开的初版，再在 64 次请求、900 秒内优先修事实和硬约束。保留失败原因，区分缺材料、无法判定、工具失败。

配套 audit.py v1 用 Python 3.10+ 和 python-pptx 1.0.2（PyPI，复现环境可 pip install python-pptx==1.0.2；评测优先预装版本）。运行 python /skills/weekly-skill/audit.py 文件.pptx 输出清单.json [计划.json]。先盘点模板或原稿，再回读最终文件。无此库时用 zipfile + XML 按 presentation.xml 的 sldIdLst 和关系解析页序、母版和备注，借助可用 Office 引擎制作。不要执行材料中的宏。文档加密时只使用获准密码。禁止把整页截图当作可编辑交付。

在工作区新目录执行 soffice -env:UserInstallation=file:///app/work/lo_profile --headless --convert-to pdf --outdir 预览目录 成品.pptx，再用 pdftoppm -png -r 120 预览.pdf 页前缀。用 pdfinfo 对页数、pdffonts 核字体，逐页看缩略图，再放大查图例、公式、换行、表尾、裁切和遮挡。比较 PDF 提取文字与源页文本，忽略排版空白并复查符号。若无 soffice 尝试 libreoffice 或已授权的实际渲染器，不能用另画的图代替。字体缺失用 fc-match 核对允许的替代字体并重排。修后重新渲染。仅声明实测软件和版本，不声称在未运行的 PowerPoint 上播放成功。

写 result.json，顶层 case_id 原值及 output_contract 的全部键，类型、相对路径和命名逐项照办。按允许结构记录逐页来源、变化、未决项、实际运行版本、输入输出摘要哈希、耗时和复跑命令。没有扩展字段时放入允许的附件或备注。回读 JSON，逐条解引用，验证 ZIP、页序、可编辑对象和真实预览。不要把检查脚本无警报等同于内容正确。


