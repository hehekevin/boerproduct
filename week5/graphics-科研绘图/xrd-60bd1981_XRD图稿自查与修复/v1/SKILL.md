---
name: xrd-figure-selfcheck-fix
description: Self-check and repair an XRD figure package in the agreed double-panel template. Reads figure.svg + figure.png + data.json (plus tools/svg2png.py), compares labels against the given data (peak position labels, sample names, PDF card numbers, legend colors), and fixes only the mismatches while preserving correct content. Never alters the experimental curve data or correct data positions. Emits repaired figure.svg, re-exported figure.png, an itemized issues.json report, and result.json. Use when the task asks to self-check and fix an XRD figure package against its data.json.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架（case_id + output_contract 全字段，status=partial）。
2. **修复以 data.json 为准**：每一项修改必须严格依据给定的 data.json 与图稿要求，不臆造。
3. **曲线数据禁改**：严禁修改实验曲线数据（SVG path 的 d 属性）与原本正确的数据位置。修复前后 path 数量必须一致。
4. **只修错误，保留正确**：只改峰位标签/样品名/PDF卡片编号/图例颜色中的错误项，正确元素不误报、不误改。
5. **SVG 与 PNG 一致**：修复后必须用 tools/svg2png.py 重导出 figure.png，与 figure.svg 内容一致。
6. **失败也交付**：任何中断仍写 result.json 与 issues.json。脚本退出码恒 0，判据看 verdict。
7. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾。

## 定位与约定
锁定子场景：给定约定双面板模板的 XRD 图稿包（figure.svg + figure.png + data.json + tools/svg2png.py），完成**自查与修复**：对照 data.json 找标注错误并只修错误，保留正确曲线与内容。
- 脚本调用（平台约定）：`python3 fix_figure.py <图稿包目录> <输出目录>`
- 输入：`/input/case.json` + 图稿包（figure.svg/figure.png/data.json/tools/svg2png.py）。
- 工作区：`/app/work`；产物：`/app/output/`（figure.svg + figure.png + issues.json + result.json）。预算 64 请求/900 秒。
- 脚本用 `find /skills /app -name fix_figure.py` 动态定位。

## 六步流程

### Step 0 — 读契约落骨架（1 次响应，必做）
读 case.json 抄 case_id + output_contract 全键，手写 result.json 骨架。定位图稿包目录（case.json 指定或 /input 下）。

### Step 1 — 读 data.json 提取正确值（1 次脚本，必做）
```bash
python3 <skills>/scripts/fix_figure.py <图稿包目录> /app/work/fix_pass1
```
脚本读 data.json 提取样品名/峰位/PDF卡片编号/图例颜色，对照 figure.svg 检查，产出 issues.json（含检查结果 + path 守恒校验）。

### Step 2 — 逐项核查标注（1-2 次响应，必做）
读 issues.json 的检查结果，逐项核对：
- 峰位标签：SVG 文本里的 2θ 值是否与 data.json 一致
- 样品名：图例/标签里的样品名是否与 data.json 一致
- PDF 卡片编号：标注的卡片号是否与 data.json 一致
- 图例颜色：图例颜色与曲线颜色映射是否一致
记录每个错误项到 issues。

### Step 3 — 只修错误（1-2 次响应，必做）
只修改错误项（改 text 内容/颜色），保留正确内容。**严禁改 path 的 d 属性**。修复后写 figure.svg。

### Step 4 — 重导出 PNG（1 次脚本，必做）
```bash
python3 <skills>/scripts/fix_figure.py <图稿包目录> /app/output
```
用 tools/svg2png.py 重导出 figure.png，校验 SVG 与 PNG 一致、path 守恒。

### Step 5 — 写 result.json 全字段并交付（1 次响应，必做）
填齐 output_contract 全字段：case_id、status、fixed_figure（svg/png 路径）、issues（逐项问题+修复）、compliance_checks（path守恒+SVG/PNG一致）、exceptions、uncertainties。status 如实。

## 输出 schema（result.json 顶层契约字段 + 核心键）
```json
{
  "case_id":"…","status":"answered|partial|input_error",
  "result":{
    "fixed_figure":{"svg":"/app/output/figure.svg","png":"/app/output/figure.png"},
    "issues":[{"element":"text","value":"原错误值","correct":"正确值","type":"peak_label|sample_name|pdf_card|legend_color","fixed":true}],
    "compliance_checks":{"curve_conservation":"enforced","svg_png_consistent":"enforced","checks":[]},
    "run_status":{"state":"success","reason":null}
  },
  "uncertainties":{"summary":"…"},"changelog":[]
}
```

## 校验器会抓的错（fix_figure.py）
1. figure.svg 不存在；2. 曲线数据被改动（path 数量变化）；3. PNG 重导出失败。

## 异常处置
| 场景 | 处置 |
|---|---|
| data.json 缺失 | 记 exceptions，只做 SVG 结构检查，不改标注 |
| svg2png.py 缺失 | 记 exceptions，PNG 无法重导出则标 partial |
| 曲线数据疑似错误 | 不擅自改，记 issues 标"疑似但未改，需人工确认" |
| 预算不足 | 已修项保留，未检查项标 unchecked，status=partial |

## 已知限制
- 仅限约定 XRD 双面板模板，不扩展任意科研图修复。
- 不自动识别未知物相、不做晶体结构分析、不下材料学结论。
- 严禁修改实验曲线数据与正确数据位置。
- examples/ 为合成示意（虚构），非正式答案。
