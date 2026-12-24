---
name: fluorescence-figure-scalebar
description: 荧光显微多通道组图与比例尺作图。读取 figure.json 组图配置、16 位多页灰度 TIFF 及 OME-XML 或同名 JSON 元数据（物理像素尺寸、位深、通道名与发射波长），按通道名对应图像页、按发射波长升序排列通道、同通道跨样品统一线性显示范围、按波长分段伪彩并得 Merge 合成、按各自物理像素尺寸绘制比例尺，输出 figure.svg（svg.fonttype=none）、figure.pdf、300 dpi figure.png 与 figure_info.json。评测器直接运行 make_figure.py，不调用 AI 现写脚本。
---

# 荧光显微多通道组图与比例尺（challenge-b4718418 · v2）

输入目录含 `figure.json`（`width_cm` 8.3/17.1 + 1–4 个样品 `name`/`file`）与多页 16 位 TIFF（+元数据），
输出 **figure.svg + figure.pdf + figure.png（300 dpi）+ figure_info.json**。

## 运行入口（平台评测器直接执行）

```sh
python -X utf8 make_figure.py <输入目录> <输出目录>
```

`make_figure.py` 位于提交包根目录；环境仅预装 matplotlib / numpy / **Pillow**（无 tifffile、无 scikit-image），
多页 TIFF 用 `PIL.Image.open` + `seek(i)` 逐页读取。退出码**恒 0**；任何异常写出占位 `figure.svg`/`figure.pdf`/`figure.png` 与带 `error` 字段的 `figure_info.json`。

定位脚本（验证式命中，禁止 `find | head -1`）：

```sh
SK=""
for d in "$PWD" "$(dirname "$0")" /app/submission /skills/fluorescence-figure-scalebar; do
  if [ -f "$d/make_figure.py" ] && [ -f "$d/SKILL.md" ]; then SK="$d"; break; fi
done
echo "SK=$SK"
```

## 输入读取规则

1. **figure.json**：`{"width_cm": 8.3|17.1, "samples": [{"name", "file"}, ...]}`；样品按数组顺序从上到下，1–4 个。
2. **元数据（二选一）**：
   - OME-TIFF：TIFF `ImageDescription`（tag 270）内 OME-XML；`Pixels` 属性 `PhysicalSizeX`、`PhysicalSizeXUnit`（缺省 µm，可能写成 `&#181;m`）、`SignificantBits`（缺省 16）；`Channel@Name`、`Channel@EmissionWavelength`（nm）。
   - 同名 JSON（去 `.ome`/`.tif` 后缀后的 `stem.json`）：键名**大小写不敏感**（`PhysicalSizeX`/`physicalsizex`/`PHYSICALSIZEX`），`Channels[{Name, EmissionWavelength}]`。
   - 单位换算：`nm`→×0.001，`um`/`µm`/`μm`/`micron`→1。
3. **图像页**：每页一个通道；各样品页顺序可能不同 → **按通道名匹配**（找不到同名时按位置兜底）；**列顺序按发射波长升序**（缺波长时用其它样品的同名通道或 600 nm）。
4. **位深**：`bit_depth = SignificantBits`（12–16）。

## 显示与合成规则

- 同一通道在所有样品间使用**完全相同**的线性显示范围 `[display_min, display_max]`：取该通道全部样品原始像素的最小值与最大值（保证 `display_min ≤ 合并像素中位数`、`display_max ≥ 合并像素第 99 百分位`），并原样写入 `figure_info.json`（原始灰度整数）。
- 波长分段伪彩（同一显示范围归一化后乘以颜色）：<490 nm 蓝 `(0,0,1)`；490–560 nm 绿 `(0,1,0)`；560–640 nm 品红 `(1,0,1)`；≥640 nm 灰白 `(1,1,1)`。
- **Merge**：通道数 ≥ 2 才画，各通道归一化伪彩**相加**后截断到 [0,1]；单通道**不画** Merge 列。
- 图像完整显示：不裁剪、不翻转、不旋转，宽高比误差 < 1%，各子图不重叠不出画布。

## 比例尺

- 每个样品按**自己的** `pixel_size_um` 计算；长度取 `1 / 2 / 5 × 10^n` 整数倍，且占所在子图宽度 `8%–40%`（优先约 22%）。
- 画法：黑底条 + 白色内芯（描边包含在条内），**可见长度误差 < 1%**；标注用 `µm`（≥1 µm）或 `nm`（<1 µm），**禁用 `um`**；标注放不下时自动改放到条右侧。
- 比例尺位于该样品的某一幅通道图内（默认第一列）。

## 排版与 gid（评分器按 gid 量测）

- `plt.rcParams['svg.fonttype'] = 'none'`，Arial 回退链，所有文字 6–8 pt，不出画布、互不重叠。
- 通道列标题按 `TextPath` 实测宽度自动 7→6 pt，仍放不下则旋转 90° 并加高顶部留白；样品名保持单行原样（7→6 pt 自适应左边距）。
- 嵌入位图分辨率：SVG 以较高 dpi 保存（`max(300, 110 px/cm × 画布)`，上限 2000），保证 ≥ `min(原图像素宽, 300 dpi × 显示宽度)`；PDF/PNG 仍 300 dpi。

| 元素 | gid | 说明 |
|---|---|---|
| 单通道灰度图 | `img-<i>-<k>` | 每幅仅一次 `imshow`；i 按 figure.json，k 按发射波长升序 |
| 合成图 | `merge-<i>` | 仅通道数 ≥ 2 时 |
| 通道列标题 / 合成列标题 | `chlabel-<k>` / `chlabel-merge` | 通道名 / `Merge` |
| 样品行标签 | `name-<i>` | 与 figure.json 样品名一致（单行原样） |
| 比例尺 / 数值标注 | `scalebar-<i>` / `scalelabel-<i>` | 位于该样品的一幅图内 |

## figure_info.json

`{"samples": [{"name", "pixel_size_um", "bit_depth", "channels": [{"name", "display_min", "display_max"}]}]}`
顺序：`samples` 同 figure.json；`channels` 同图上列顺序（发射波长升序）。

## 判断规则（易错点）

- 像素尺寸单位不是 µm 时先换算（如 `PhysicalSizeX=500` + `nm` → 0.5 µm）；`&#181;` 等实体需解码为 `µ`。
- 页顺序与通道顺序不一致时按通道名而不是页码对应；列顺序按波长而非元数据出现顺序。
- 比例尺长度的物理换算：`len_um = frac × (W_px × pixel_size_um)`，再取 1/2/5×10^n 候选（8%–40%）。
- 单通道不画 Merge，也不出现 `merge-*`/`chlabel-merge`。

## 自检与复用

```sh
# 合成演示（192×192 两样品两通道，自建输入，示意非正式答案）
python3 examples/make_demo_inputs.py /tmp/demo_in
python3 make_figure.py /tmp/demo_in /tmp/demo_out
ls /tmp/demo_out   # figure.svg  figure.pdf  figure.png  figure_info.json
```

自检要点：图宽 = `width_cm`（±0.05 cm）；全部 gid 齐全；字号 6–8；`figure_info.json` 的 `display_min/max` 等于该通道跨样品池化最小/最大值；比例尺标注不含 `um`。

## 限制

- 仅支持 OME-XML（tag 270）或同名 JSON 两种元数据；不解析专有仪器格式。
- 图像为单通道 16 位灰度多页 TIFF；不支持 RGB TIFF、Z 轴多平面投影或非方形像素（X≠Y 时按 X 取值）。
- 视野过大（>1024 px）时 SVG 因嵌图体积变大，仅在评测输出目录生成、不入提交包。
- 不联网，不调用外部渲染器或生图模型。
