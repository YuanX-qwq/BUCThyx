# SUBMISSION

## 好任务

**面向哪类任务。** 本 Skill 面向科研系列图（2–8 张同一套研究里的示意图/流程图/协议图）的**素材复用与风格统一**：给定一组图稿、一份参考样式（`style.json`）、可能还有素材表（`assets_map.json`，指定“样本管 / 培养箱 / 酶标仪”这类对象必须用同一份素材）与术语表（`terms.csv`），要求把同一系列里画法不一、配色不一、字体不一的同类对象统一到一套视觉规则，并在新增或替换一张图时继续沿用这套规则。

**典型输入。** `/input/case.json` + `task.md`；`inputs/series/*.svg`（2–5 张图）；`style.json`（配色/字体/字号/线宽/圆角/箭头）；可选 `assets_map.json` + 独立的素材 SVG；可选 `terms.csv`（术语的规范写法与变体）。**期望产出**：风格统一后的可编辑 SVG（按 case 要求附 PNG 预览）、可复用的素材对应关系与样式配置、满足 `output_contract` 的 `result.json`。

**明确不处理。** 不创造新的科学内容、数据点、面板或结论；不把光栅照片“矢量化重绘”；不承担“从数据表生成图表”的工作；也不追求某个期刊的具体排版规范——那是样式表该给定的东西。输入若只有光栅图，本 Skill 会如实说明并走 §9 的模型兜底路径，而不是假装完成。

**为什么值得做。** 这是科研写作里重复度最高、又最容易被评审一眼看穿的工作：同一套图里箭头一粗一细、字体一衬线一黑体、同一个“培养箱”画了三遍还各不相同，读者会先怀疑图、再怀疑数据。手工统一一次要几十分钟且容易漏改；新增一张图又要重来。把“怎么统一”固化成可执行的规则与脚本，收益会随图数量线性放大——这也是本 Skill 把决策写成 `style.lock.json`、把对象写成共享 `<symbol>`、把校验写成机械检查的原因。

## 好作品

**分工。**

| 文件 | 职责 |
| --- | --- |
| `SKILL.md` | 入口：适用/不适用、硬规则（不改内容、不写凭证、交付文件而非建议）、输入契约、流程、校验口径、复用与兜底、检查清单 |
| `scripts/serieskit.py` | 唯一入口 CLI：`run`（全流程）/`plan`/`apply`/`verify`/`extend`/`info`；`run` 一条命令产出全部交付物 |
| `scripts/stylelock.py` | 量测全系列 → 构建 style lock：配色角色与映射表、字号阶梯、线宽、圆角、箭头、画布 |
| `scripts/assets.py` | 读取各种形状的 `assets_map.json`；把每份素材规范成内容盒对齐的 `<symbol>`；按 id/class/别名/图注定位并替换；输出可复用素材表 |
| `scripts/terms.py` | 术语表解析与边界安全的标签替换（整串匹配才改大小写） |
| `scripts/restyle.py` | 逐图施加样式：颜色/透明度/渐变扁平化、字体字号字重、线宽线帽、圆角、箭头、画布、语义 `data-role` |
| `scripts/verify.py` | 机械校验：调色板/字体/字号/线宽/箭头合规、跨图一致、标签多重集、对象数与内容盒、素材落位与几何哈希、术语、交付文件 |
| `scripts/raster.py` | PNG 导出链：cairosvg → rsvg-convert → inkscape → ImageMagick → headless Chrome → 内置 Pillow 渲染器（无外部依赖，覆盖本 Skill 输出的 SVG 子集） |
| `scripts/contract.py` | 输入发现 + `output_contract` 解释 + `result.json` 装配（缺字段写 null 并列出，不编造） |
| `scripts/svgcore.py` | SVG 解析/序列化、颜色空间、变换、包围盒 |
| `scripts/selftest.py` | 36 项断言的自测：默认样式一致性、解析器行为、示例端到端、可重复性、素材与术语、`extend` |
| `docs/` | 契约、样式规则（含阈值）、校验口径与失败处置、限制、复用方法 |
| `resources/` | 默认样式表、可替换调色板、图像模型兜底提示词 |
| `schemas/` | `result.json` / `style.lock.json` / `assets_map.json` 的 JSON Schema |
| `examples/case-01-01/` | 两图示例 + 期望结果说明（可本地跑通） |

**主要步骤与判断规则。**（1）**量测**全系列的颜色、字体、字号、线宽、圆角与文本清单；（2）**建锁**——每张图的主导填充色统一为 `accent`，其余类别色保留色相但继承 accent 的明度/彩度；中性色按 CIELAB 明度落到 ink/panel/rule/surface；字号按“每图等级排名”落到共享阶梯（最大即 title，最小即 caption）；线宽统一到 `base`（真正的细线 `hairline`）；圆角、箭头、画布各一个 token；（3）**素材规范化**——一份素材只生成一个 `<symbol>`（viewBox 取内容盒），全系列共用，因此“同一个对象画法不一致”在机制上被消除；（4）**逐图施加**——术语 → 素材 → 样式 → 画布 → 溯源元数据，**位置/节点数/阅读顺序一律不动**；（5）**出图与校验**——SVG + PNG，生成 `style.lock.json`、`assets_map.json`、`term_map.json`、`reports/*.json` 与 `result.json`。

**怎样调用与复用。** 一条命令 `python3 /skills/weekly-skill/scripts/serieskit.py run --input /input --output /app/output`；新增/替换一张图用 `extend --style config/style.lock.json --assets config/assets_map.json --figure new.svg`，因为素材表内嵌了规范化后的 `<symbol>`，换案例也能直接复用；改配色只需改 `style.lock.json` 后 `apply` 重渲染全系列。任何检查失败都按 `docs/checks.md` 的处置表修因（通常是给对象组补 `id`），不允许删内容或手改 SVG 绕过。

## 好效果

**实际做过的验证**（全部在本机交互式跑过，命令可复现）：

1. **四个模拟案例端到端**：按题目公开素材清单复刻的 `01-01`（2 图）、`01-02`（3 图）、`01-03`（2 图 + `assets_map.json` + 3 个素材）、`01-04`（2 图 + `terms.csv`），每个案例 `reports/verification.json` 均为 `fail: 0`（分别 19/27/23/20 项通过）。输入被刻意做成互相冲突：黑体 vs 衬线、14 vs 3 px 圆角、`#4C78A8` vs `#2F6FB2`、1.2 vs 2.6 px 线宽、实心 vs 空心箭头、同一个样本管两种画法、`OD 600`/`OD-600`/`optical density at 600 nm` 混用。输出系列在调色板、字体、字号阶梯、线宽、圆角、箭头上完全一致，标签多重集 100% 保留，内容盒位移 0.0000。
2. **素材一致性**：`01-03` 两图原来各画了一个样本管（几何不同），输出两图都改为同一个 `asset-sample-tube` 符号，`assets_map.json` 记录同一 `geometry_hash`、每图落位坐标与预期数量；素材未出现在某图时给出 `assets.missing` 警告而不是猜测补画。
3. **术语统一**：`01-04` 中 `OD 600`、`OD-600`、`optical density at 600 nm` 全部归一为 `OD600`，数值与单位未被触碰；`terms.canonical` 通过“再规范化一次不变”判定，而不是简单的字符串包含。
4. **可重复性**：同一输入连跑两次，两张输出 SVG 字节级相同（`selftest.py` 断言）。
5. **复用**：用 `01-03` 的 lock + 素材表对一张新图执行 `extend`，新图直接得到同一套配色/字体/箭头与同一个样本管符号。
6. **自测**：`python3 scripts/selftest.py` → 36 项通过、0 失败（含默认样式资源与代码常量一致性、颜色/字号/线宽解析、示例端到端、确定性、素材与术语、`extend`）。
7. **边界用例**：另外跑了四类"不常规"输入——单图系列；含渐变/滤镜/半透明/内嵌 `<image>` 的图；`case.json` 缺失只有图稿；完全没有 `style.json`。四类都不崩、都给出正确结论（含渐变扁平化、滤镜移除、`<image>` 原样保留、`case.json` 缺失时回落到目录扫描并写进 `notes`），并且把"素材文件不存在"从误判的 `fail` 修正为 `warn`——这条是回归时发现的真实缺陷，已修复并复测。

**仍会失败或有限制的情况。**（1）**光栅源图**：像素无法矢量重绘，只能走提示词兜底并在 `result.json.notes` 标注“模型生成、未经机械校验”；（2）**对象没有任何可绑定信号**（无 id/class、附近也没有可匹配图注）时不猜位置，直接报 `assets.missing`；（3）**一张图里存在两个“主导类别色”** 时会被统一为同一个 accent，若二者语义不同应显式写进样式表（`signal`/`accent_2`）；（4）**手绘语义色**（例如红色表示异常）只有带 `error|warn|alert` 的 class/id 才保留为 `signal`；（5）**极端多面板期刊图**（数百个刻度标签）在字号阶梯上可能被压平；（6）**PNG 预览依赖运行时**：无任何光栅化器时仍交付 SVG 并在报告中说明。以上都写进了 `docs/limits.md`，没有把未做的检查写成已通过。
