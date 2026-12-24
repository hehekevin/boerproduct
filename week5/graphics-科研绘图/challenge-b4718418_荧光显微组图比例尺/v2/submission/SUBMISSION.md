# 好任务
**面向的任务**：荧光显微多通道组图与比例尺作图——把多个样品的 16 位多页灰度 TIFF 按 `figure.json` 排成「样品 × 通道（+Merge）」面板，统一显示范围、伪彩合成，并按各自物理像素尺寸画准确比例尺。
- 输入：`figure.json`（`width_cm` 8.3/17.1、1–4 个样品的 `name`/`file`）；多页 16 位 TIFF；OME-XML（TIFF tag 270）或同名 JSON 元数据（`PhysicalSizeX`、单位、`SignificantBits`、`Channels[].Name/EmissionWavelength`）。
- 产出：`figure.svg`（`svg.fonttype='none'`）、`figure.pdf`、300 dpi `figure.png`、`figure_info.json`（每样品 `pixel_size_um`/`bit_depth`/每通道 `display_min`/`display_max`）。
- 不处理：RGB TIFF、Z 轴多平面投影、专有仪器原始格式；单通道组图不画 Merge。
- 价值：荧光组图的可比性依赖「同通道同显示范围」与「按各自像素尺寸换算的比例尺」；页序/通道顺序/单位/`&#181;` 实体等真实数据噪声极易导致错列、错比例尺与不可比灰度，适合用确定性脚本固化。

# 好作品
单一主脚本 `make_figure.py` + 入口 `SKILL.md`：评测器直接执行 `python -X utf8 make_figure.py <输入目录> <输出目录>`，不依赖 AI 现写代码；仅用 matplotlib/numpy/Pillow（无 tifffile/scikit-image）。
- **元数据链**：先 `Image.open(...).tag_v2[270]` 解析 OME-XML（XML 实体解码 `&#181;`→`µ`，单位 nm/µm/μm/um/默认 µm，`SignificantBits` 缺省 16，`EmissionWavelength` 缺则用 `ExcitationWavelength`）；否则读同名去后缀 JSON（`norm_key` 去大小写/下划线/空格，递归匹配键）。
- **页与通道映射**：`seek(i)` 读全部页为 float；按通道名（trim + 忽略大小写）对应到样品页，找不到时按位置兜底；列顺序按发射波长升序（缺波长用其它样品同名通道或 600）。
- **显示与合成**：每通道池化全部样品像素，`lo=min, hi=max`（`hi≤lo` 时 `lo+1`）作为所有样品该通道的同一线性显示范围，满足 `lo ≤ 合并中位数`、`hi ≥ 合并 99 百分位`；伪彩分段 <490/490–560/560–640/≥640；≥2 通道才画 `Merge`（归一化伪彩相加后截断）。
- **比例尺**：`scalebar_candidates` 枚举 `1/2/5×10ⁿ` 且占图宽 8%–40%，优先约 22%；黑底条 + 白芯（描边内含），`gid=scalebar-i`；标注 `µm`/`nm`（禁用 `um`），放不下自动改放条右侧；标签 `scalelabel-i`。
- **排版与分辨率**：`TextPath` 实测列标题/样品名宽度，标题 7→6 pt，仍超宽则旋转 90° 并加高顶部；样品名单行原样；`svg.fonttype='none'`、Arial 回退链（Arial 首位）、文字 6–8 pt；SVG 仅提高嵌入位图 dpi（`max(300, 110 px/cm × 画布)`，上限 2000）以满足「嵌入位图分辨率 ≥ min(原图像素宽, 300 dpi × 显示宽度)」，PDF/PNG 仍 300 dpi。
- **可靠性**：退出码恒 0；异常时写占位 SVG/PDF/PNG 与带 `error` 的 `figure_info.json`。

# 好效果
本地验证（2026-12-24，Windows + Python 3.11 + matplotlib 3.11.2 / numpy 2.4.6 / Pillow 13.0.0）：
- **公开示例**（`ctrl.ome.tif` + `sirna.tif` + `sirna.json`，17.1 cm）：约 3.6 s 产出 `figure.svg` 484.72 × 251.50 pt（17.1 × 8.87 cm，2.09 MB）、`figure.pdf`、`figure.png`、`figure_info.json` 984 B；gid 齐全（`img-1-1..3`、`img-2-1..3`、`merge-1/2`、`chlabel-1..3`、`chlabel-merge`、`name-1/2`、`scalebar-1/2`、`scalelabel-1/2`）；两个样品 `pixel_size_um=0.108`、`bit_depth=12`；通道显示范围 DAPI 43–1861、Alexa Fluor 488 42–2192、Alexa Fluor 568 31–2923，等于池化最小/最大值（各通道 min ≤ 合并中位数 103/104/103、max ≥ 合并 99 百分位 1561/1661/301）；比例尺标注 `10 µm`；字号 6.2/7 pt；嵌入位图 458 px ≥ min(512, 300 dpi × 3.58 cm ≈ 423 px)。
- **合成场景 3 组**（独立校验脚本逐项断言，全部通过，输出 `ALL B47 TESTS PASSED`）：
  1. 8.3 cm、3 样品 2 通道（DAPI 461 / Cy5 670）：OME 12 bit 0.12 µm、OME 页序反向 14 bit 0.25 µm、JSON 0.5 µm（`PhysicalSizeX=500, nm`，键名大小写混写）；不同画幅 256×400 / 300×256 / 256×300。
  2. 17.1 cm、1 样品单通道竖图 1024×256、0.065 µm：不出现 `merge-*`/`chlabel-merge`。
  3. 8.3 cm、4 样品 4 通道（461/519/603/668 nm）、长样品名、横竖画幅交替、OME/JSON 交替：标题自动 7→6 pt 或旋转 90°，无重叠、无出画布。
  - 校验项：图宽 ±0.05 cm；gid 存在与计数；全部文字 6–8 pt、在画布内且两两不重叠（含旋转文本）；`<image>` 宽高比误差 <1%；比例尺可见长度占图宽 8%–40% 且与标注换算误差 <1%、标注不含 `um`；`figure_info.json` 顺序、位深、显示范围与池化统计一致。
- **合成演示**（`examples/make_demo_inputs.py`，192×192 两样品两通道 12/14 bit）：`figure.svg` 235.28 × 158.32 pt（8.3 cm），文本 `DAPI/GFP/Merge/Control/siRNA/5 µm/10 µm`，比例尺按 0.16 µm 与 0.32 µm 各自换算。
- `py_compile` 通过；全程离线。

## 限制
1. 仅支持 OME-XML（tag 270）或同名 JSON 元数据；不解析专有仪器私有格式。
2. 仅单通道 16 位灰度多页 TIFF；不支持 RGB、Z 堆叠投影；X/Y 像素尺寸不同时按 `PhysicalSizeX` 等比显示。
3. 公开示例完整输出（SVG 2.09 MB / PDF 1.2 MB / PNG 1.8 MB）超出提交包文本与单文件 500 KB 限制，未入包；`examples/public_example/figure_info.json` 是公开示例的真实输出，`examples/demo_synthetic/` 提供可入包的小尺寸合成演示。
4. 未在平台评测环境运行，以上均为本地验证结果。
