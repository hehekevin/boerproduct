---
name: fluorescence-figure-scalebar
description: Compose a multi-channel fluorescence microscopy figure with a correct scale bar. Reads the figure.json layout config and 16-bit grayscale TIFF images with OME-XML or sidecar JSON metadata (physical pixel size, bit depth, channels), matches samples and channels, unifies the display range per channel, applies pseudo-color and Merge compositing per rules, and computes the scale bar length from the physical pixel size. Emits figure.svg, figure.pdf, a 300-dpi figure.png, figure_info.json and result.json. Use when the task asks to build a fluorescence microscopy panel figure with an accurate scale bar.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架（case_id + output_contract 全字段，status=partial）。
2. **通道/样品正确对应**：各样品与荧光通道准确对应，通道顺序按输入，不弄混。
3. **显示范围统一**：同一通道在不同样品间灰度显示范围一致；伪彩上色与 Merge 按给定规则。
4. **比例尺按物理尺寸**：比例尺长度严格按实际物理像素尺寸计算，不做估计。
5. **保留完整视野与纵横比**：不得裁剪视野、不得非等比拉伸；严禁生图模型重绘或篡改真实显微结构。
6. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
7. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾。

## 定位与约定
锁定子场景：给定组图配置 figure.json + 多页 16 位灰度 TIFF + OME-XML/同名 JSON 元数据，完成**多通道荧光显微组图 + 比例尺标注**。
- 脚本调用（平台约定）：`python3 make_figure.py <输入目录> <输出目录>`
- 输入：figure.json + *.tif/*.tiff + 元数据（OME-XML 或同名 JSON：物理像素尺寸/位深/通道）。
- 工作区：`/app/work`；产物：`/app/output/`（figure.svg + figure.pdf + figure.png 300dpi + figure_info.json + result.json）。预算 64 请求/900 秒；仅标准库。
- 脚本用 `find /skills /app -name make_figure.py` 动态定位。

## 六步流程

### Step 0 — 读契约落骨架（1 次响应，必做）
读 case.json 抄 case_id + output_contract 全键，手写 result.json 骨架。

### Step 1 — 读配置与元数据（1 次脚本，必做）
```bash
python3 <skills>/scripts/make_figure.py <输入目录> /app/work/fig_pass1
```
脚本读 figure.json + TIFF 元数据（物理像素尺寸/位深/通道），产出 figure_info.json（含比例尺计算）。

### Step 2 — 核对通道与显示范围（1 次响应，必做）
读 figure_info.json 核对：样品/通道对应、显示范围统一、位深换算、比例尺像素长度。发现错误修正后重跑。

### Step 3 — 生成组图（1 次脚本，必做）
```bash
python3 <skills>/scripts/make_figure.py <输入目录> /app/output
```
生成 figure.svg/figure.pdf/figure.png + figure_info.json。显微图像保留为位图，SVG 文字可编辑。

### Step 4 — 自检（1 次响应，必做）
核对：通道对应正确、显示范围一致、比例尺准确、导出文件与 figure_info.json 记录一致。

### Step 5 — 写 result.json 全字段并交付（1 次响应，必做）
填齐 output_contract 全字段：case_id、status、figure（svg/pdf/png 路径）、figure_info、compliance_checks、exceptions、uncertainties。status 如实。

## 输出 schema（result.json 顶层契约字段 + 核心键）
```json
{
  "case_id":"…","status":"answered|partial|input_error",
  "result":{
    "figure":{"svg":"/app/output/figure.svg","pdf":"/app/output/figure.pdf","png":"/app/output/figure.png"},
    "figure_info":{"physical_size_um":0.1,"bit_depth":16,"scale_bar_pixels":100,"channels":["DAPI","GFP"]},
    "compliance_checks":{"channel_mapping":"enforced","display_range":"enforced","scale_bar":"enforced","checks":[]},
    "run_status":{"state":"success","reason":null}
  },
  "uncertainties":{"summary":"…"},"changelog":[]
}
```

## 校验器会抓的错（make_figure.py）
1. figure.json 缺失；2. 元数据无法解析；3. 脚本异常。

## 异常处置
| 场景 | 处置 |
|---|---|
| 元数据缺失 | 记 exceptions，比例尺标 scale_unknown，不估计 |
| TIFF 无法读取 | 记 exceptions，保留占位，不重绘显微结构 |
| 通道/样品对不上 | 记 exceptions，按输入为准，不臆造 |
| 预算不足 | 已完成部分保留，未完成标 unchecked，status=partial |

## 已知限制
- 保留完整视野与原始纵横比，不裁剪、不拉伸。
- 严禁生图模型重绘或篡改真实显微结构。
- 不做细胞计数、图像分割、病理诊断。
- examples/ 为合成示意（虚构），非正式答案。
