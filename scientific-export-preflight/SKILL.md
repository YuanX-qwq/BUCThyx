---
name: scientific-export-preflight
description: 从给定 make_figure() 和期刊技术要求生成 TIFF、PDF 或 EPS，复查成品尺寸、渲染、字体、矢量、色彩、线宽和大小，交付可追溯的 preflight.json 与案例元数据。
---

# 按案例导出和预检

必须实际运行。入口同目录的 export_artwork.py 是可改的通用起点。每次在工作区生成适配本例的副本，保持输入和挂载目录只读。不要只交脚本或讲解。

## 明确契约
先读 /input/case.json、其中 task_file、实际配置、作图脚本及资源限制。确认 output_root、output_contract、file_name 大小写、预检字段层级和数值单位。没有这些固定路径时按当前任务书。列出每项要求的原键、值、单位、上下限、容差、适用对象、实测工具。运行前查现有 Python 模块与命令。只执行平台提供的可信脚本，在允许目录解析相对数据。禁止网络、伪造数据和覆盖输入。

复制 export_artwork.py 到工作区，运行
`python export_artwork.py <要求.json> <作图脚本.py> <输出目录>`
三个参数都用实际路径。脚本需要 Matplotlib、Pillow；PDF 优先 PyMuPDF，备选 Poppler 的 pdfinfo、pdffonts、pdftoppm、pdftocairo；EPS 渲染用 Ghostscript。缺依赖时按可用工具改副本，如用 pypdf 读取资源和内容流、用 gs 渲染 PDF。缺验证手段时 measured 为 null、pass 为 false 并说明。

**先适配再运行。** 脚本默认平铺 file_name、format、width_mm、height_mm、dpi、color_mode、compression、min_linewidth_pt、max_file_size_bytes 等。对嵌套字段、单位和别名在 main 中保留原配置并另建规范化参数，例如 size_cm.width ×10、width_in ×25.4、resolution_dpi → dpi、tiff_compression → compression。按题意区分 MB 和 MiB。布尔禁令需翻转逻辑。把实测映射回原键和单位，新增检查也写入 checks。若案例要求数组或其他字段，改序列化代码。不得删掉未识别要求来通过。dpi 若只控制矢量中的位图，不作为 PDF 整页属性。无位图时按契约处理不适用项。

## 从原稿输出
调用 make_figure()，保留所有轴、图例、色条、注释、数值、范围和顺序。先保存原稿参考渲染到工作区。一个尺寸时保持比例，两项齐全则设固定英寸画布。禁止 tight 裁页。重绘后检查轴外文字、图例、共享轴和数学符号。溢出优先调整内部边距、图例位置或行距，避免手工定位轴被自动布局移走。按规定最小字号和线宽处理轴脊、曲线、误差棒、集合、标记边和刻度，保留无描边对象。检查 findfont 实际路径及字符覆盖，缺字时用允许的已安装字体替换，保留负号和公式。

- TIFF 按 round(mm × dpi / 25.4) 原生绘制，按题定底色合成透明区。L 为单通道灰度，RGB 不含 alpha，CMYK 第四通道为 K。指定 ICC 时使用 ImageCms 和给定配置，普通 convert 不证明色彩校准。回读两轴分辨率和单位、像素、位深、压缩标签、通道和字节数。物理尺寸从像素和实测 dpi 反推。核对压缩码 1/5/8/32773 对应无压缩/LZW/Adobe Deflate/PackBits。位图线宽需按案例检查实际像素截面，源线宽只作辅助。
- PDF 保持路径和可提取文字，检查实际页数、MediaBox 与 CropBox、字体子集与嵌入流、Type 3、文本提取和绘制路径。CID 字体查 DescendantFonts 下 FontDescriptor 的 FontFile 系列。判断整页栅格化要结合图片覆盖面积与路径内容，单个背景矩形不足以证明。透明度查实际用到的 ExtGState 的 ca/CA、SMask 和图像遮罩。颜色检查内容流及图像色彩空间，不能用屏幕渲染模式替代。若有位图，用原像素除以放置英寸核算双轴有效 dpi，区分原始图和渲染采样。
- EPS 查 EPSF、BoundingBox 和 HiResBoundingBox，整数框应向外包住精确框。按要求区分 Type 42 字体程序、条件回退和转曲。检查实际 stroke、setlinewidth 和缩放上下文，脚本的 EPS 数值只适用于未缩放的标准 Matplotlib 输出。用 gs -dSAFER -dBATCH -dNOPAUSE -dEPSCrop -sDEVICE=png16m -r144 -sOutputFile=proof.png 文件名 渲染。EPS 不原生支持半透明，禁止直接忽略后端警告。均匀底色的孤立对象按 α前景+(1−α)背景 预混；重叠区域按原层序局部合成，允许时仅将必要图层栅格化，保持文本和轴为矢量。要求纯矢量时优先分区预混，冲突如实说明。

## 实测、返修和交付
脚本自动读取输出，打印失败键。查看 preflight.json 和 stderr。另在工作区打开成品渲染与参考并排检查，逐项数面板、曲线、图例、单位、极值刻度，放大四边、上下标和特殊字符。脚本的边界检测仅为预警，不能代替完整性检查。无法看图时用渲染差分、文字提取和实际包围框交叉核验，说明局限。按证据补充检查，明确区分源图测量与成品测量。超限优先无损压缩、字体子集、清理冗余，禁止降到要求以下或把插值说成恢复细节。

每次修复从源图重导并重新测全部项目。所有最终检查都写 required、measured、pass 布尔值；all_pass 必须是全部单项的逻辑与。未执行的外部软件检查不可声称兼容。确保报告针对最终文件，失败保留原因。最后读取 output_contract，用 Python 写 output_root/result.json，顶层 case_id 复制原值，每个契约键按其类型填值，path 用规定路径字符串，图名取实际 file_name。不要把契约描述对象写进结果。重新解析两个 JSON 并逐个打开所指文件。只留要求的成品、报告和元数据，临时图与脚本留在工作区。
