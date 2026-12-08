---
name: curve-digitize-redraw
description: Recover readable data from a curve image (PNG/JPG) and redraw it as an editable vector figure. Reads the image plus meta.json (axis ticks/types/labels, series names/colors/chart types), calibrates pixels to values (linear or log or proportional vertical axis), separates series by color with connected-component filtering, extracts line (per-column median) or bar (per-bar top) data, writes data.csv (header series,x,y) and redraws figure.svg whose text is real <text> and data objects are real <polyline>/<rect> vector elements — never embeds the bitmap. Pure standard library (no PIL/numpy). Use when the task asks to digitize a curve image into data plus editable vector.
---

# 曲线图片数据恢复与可编辑重绘（S05）

## 强制执行协议（最高优先级）
1. **第 0 步先落骨架**：读 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架（case_id + 全字段，status=partial）。
2. **纯标准库读图**：PNG 走 `pngkit`（全形态：RGBA/16bit/调色板/Adam7）、JPEG 走 `jpegkit`（baseline）；**不依赖 PIL/numpy/matplotlib**（沙箱无 numpy 确证）。
3. **标定准确**：横轴线性；纵轴线性/对数(log)/按框高比例(proportional)，图像 y 向下、数值 y 向上正确反转。
4. **系列分清**：按 meta 颜色做颜色距离分割 + 连通域过滤（按 x 跨度剔除图例短线/抗锯齿噪声），line 取列中位、bar 取列顶。
5. **数据反映原图**：data.csv 数值来自对真实图片的自动提取，非预置、非编造。
6. **真矢量重绘**：figure.svg 文字为 `<text>`、曲线为 `<polyline>`、竖棒为 `<rect>`，**严禁嵌入位图/base64 冒充矢量**。
7. **失败也交付**：任何中断仍写 data.csv + figure.svg + result.json，脚本退出码恒 0，判据看 status。

## 定位与约定
- 输入：PNG/JPG 曲线图（折线/竖棒）+ meta.json（坐标刻度/轴类型/轴名/系列名/颜色/图表类型）。
- 脚本调用（平台约定）：`python3 digitize.py <图片> <meta.json> <输出目录>`
- 输出：`data.csv`（表头固定 `series,x,y`）+ `figure.svg`（可编辑矢量）+ `result.json`（平台统一约定）。
- 工作区 `/app/work`，产物 `/app/output`；预算 64 请求 / 900 秒。
- 脚本定位：`find /skills /app -name digitize.py`，命中 `scripts/digitize.py`（标志文件存在）才采用。

## 流程
### Step 0 — 读契约落骨架（必做）
读 `/input/case.json` 抄 case_id + output_contract 全键，写 result.json 骨架（status=partial）。

### Step 1 — 定位输入（必做）
确认图片（.png/.jpg/.jpeg）与 meta.json 实际挂载路径（以题面为准）。脚本已兜底：路径无效时递归 `/input`、`/app/work`、`/app` 按扩展名与特征键（meta.json 含 series/axes/x_axis/y_axis/x_min/y_min）自动识别。

### Step 2 — 运行脚本提取 + 重绘（必做，1 次）
```bash
python3 <skills>/scripts/digitize.py <图片> <meta.json> /app/output
```
脚本单次完成：读 meta 建标定 → 坐标框检测（墨水=低饱和深色，双档阈值覆盖竖棒被遮挡场景）→ 按色分割（阈值自适应抗锯齿 + bar 走 JPEG 漂移宽容）→ 连通域过滤 → line/bar 提取 → 像素转数值（含 log/proportional 反转）→ 写三件套。

### Step 3 — 自检（必做）
1. 系列分清：data.csv 系列数与 meta 一致，各系列 x/y 范围合理。
2. 标定准确：横轴两端对齐 meta min/max；对数轴 y 随像素单调、无负/零值；proportional 轴 y∈[0,1]。
3. 数据反映原图：曲线趋势/竖棒顶点与原图可辨认形状一致，无图例色块污染。
4. SVG 真矢量：figure.svg 含 `<polyline>`/`<rect>` + `<text>`，无 `<image>`/base64。

### Step 4 — 写 result.json 全字段（必做）
status 如实（success/partial/failed），补齐 calibration（plot_box/box_source/x_range/y_range/y_scale）、series（name/type/n_points）、vector_redraw（svg_is_vector/svg_has_text/no_bitmap_embedded）。

## 异常处置
| 场景 | 处置 |
|---|---|
| meta.json 缺坐标刻度 | 记 notes；无法标定则 y 用 0-100 默认兜底，标 partial |
| 图片缺失 / 无法解码 | 降级空轨迹，仍写 data.csv（仅表头）+ figure.svg + result.json，status=failed |
| 系列无法区分 | 能分几系列分几系列；颜色全缺失或分割失败时整图彩色像素兜底提取第一条 |
| 对数轴出现非正值 | 记 notes，非正值无法取 log，按线性兜底 |
| 预算不足 | 已提取系列保留，status=partial |

## 已知限制
- 恢复是图片估读，不等于找回原始测量记录。
- 严禁将位图整体嵌入 SVG 冒充矢量重绘。
- 不扩展为自然照片/概念插画/工程图纸矢量化。
- JPEG 仅支持 baseline（progressive 明确抛错降级）；纯标准库，零第三方依赖，不预置正式答案。
- examples/meta.json 为输入格式示意，不含正式答案。