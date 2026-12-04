---
name: curve-digitize-redraw
description: Recover readable data from a curve image and redraw it as an editable vector figure. Reads the image plus meta.json (axis ticks, axis types, axis names, series names/colors/chart type), performs pixel-to-value calibration (linear or log vertical axis), separates series by color, extracts estimated data, writes data.csv (header series,x,y), and redraws an editable figure.svg whose text is real text and whose curves are real vector path elements. Never embeds the bitmap into the SVG to fake vectorization. Use when the task asks to digitize a curve image and redraw it as editable vector.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架（case_id + output_contract 全字段，status=partial）。
2. **标定准确**：按 meta.json 完成横纵像素→数值标定（横轴线性；纵轴线性/对数/按坐标框高度比例）。
3. **系列分清**：按颜色/类型正确区分不同系列。
4. **数据反映原图**：data.csv 的数值与形状反映原图可辨认内容（估读，非原始测量）。
5. **真矢量重绘**：figure.svg 文字是 text 可编辑、曲线是真实 path 矢量图元，**严禁把位图整体嵌入 SVG 冒充矢量**。
6. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
7. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾。

## 定位与约定
锁定子场景：给定 PNG/JPG 曲线图 + meta.json，完成**数据恢复 + 可编辑矢量重绘**。
- 脚本调用（平台约定）：`python3 digitize.py <图片> <meta.json> <输出目录>`
- 输入：图片 + meta.json（坐标刻度/轴类型/轴名/系列名/颜色/图表类型）。
- 工作区：`/app/work`；产物：`/app/output/`（data.csv 表头 series,x,y + figure.svg + result.json）。预算 64 请求/900 秒；仅标准库。
- 脚本用 `find /skills /app -name digitize.py` 动态定位。

## 六步流程

### Step 0 — 读契约落骨架（1 次响应，必做）
读 case.json 抄 case_id + output_contract 全键，手写 result.json 骨架。

### Step 1 — 读 meta 建立标定（1 次脚本，必做）
```bash
python3 <skills>/scripts/digitize.py <图片> <meta.json> /app/work/dig_pass1
```
脚本读 meta.json 建立像素→数值标定（含对数轴），产出标定信息。

### Step 2 — 视觉估读数据（1-3 次响应，必做）
Agent 用视觉识别原图：区分系列（按颜色/类型）、沿各系列曲线估读像素点、记录坐标框比例。把估读点写进 meta.json 的 estimated_points（每系列一个点列表 [rx, ry]，rx/ry 为 0-1 比例）。

### Step 3 — 数据转数值（1 次脚本，必做）
```bash
python3 <skills>/scripts/digitize.py <图片> <meta.json> /app/output
```
脚本按标定把像素比例点转数值，写 data.csv（series,x,y），重绘 figure.svg（真实矢量）。

### Step 4 — 自检（1 次响应，必做）
核对：系列分清、标定准确（含对数轴）、data.csv 反映原图形状、SVG 文字可编辑+曲线为矢量图元（无嵌位图）。

### Step 5 — 写 result.json 全字段并交付（1 次响应，必做）
填齐 output_contract 全字段：case_id、status、data_csv、figure_svg、calibration、compliance_checks、exceptions、uncertainties。status 如实。

## 输出 schema（result.json 顶层契约字段 + 核心键）
```json
{
  "case_id":"…","status":"answered|partial|input_error",
  "result":{
    "data_csv":"/app/output/data.csv",
    "figure_svg":"/app/output/figure.svg",
    "calibration":{"x_range":[0,100],"y_range":[0.1,10],"y_type":"log"},
    "compliance_checks":{"series_separation":"enforced","calibration":"enforced","vector_redraw":"enforced","checks":[]},
    "run_status":{"state":"success","reason":null}
  },
  "uncertainties":{"summary":"…"},"changelog":[]
}
```

## 校验器会抓的错（digitize.py）
1. meta.json 缺失/无法解析；2. 脚本异常。

## 异常处置
| 场景 | 处置 |
|---|---|
| meta.json 缺失坐标刻度 | 记 exceptions，无法标定则标 partial |
| 系列无法区分 | 记 exceptions，能分几系列分几系列 |
| 对数轴出现非正值 | 记 exceptions，非正值无法取 log |
| 预算不足 | 已提取系列保留，未提取标 unchecked，status=partial |

## 已知限制
- 恢复是图片估读，不等于找回原始测量记录。
- 严禁将位图整体嵌入 SVG 冒充矢量重绘。
- 不扩展为自然照片/概念插画/工程图纸矢量化。
- examples/ 为合成示意（虚构），非正式答案。
