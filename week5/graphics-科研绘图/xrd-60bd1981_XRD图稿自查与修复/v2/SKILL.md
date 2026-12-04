---
name: xrd-figure-selfcheck-fix
description: Self-check and repair an XRD figure package in the agreed double-panel template. Runs fix_figure.py against the package (figure.svg + figure.png + data.json + tools/svg2png.py) to mechanically detect label mismatches and always produce the four deliverables (repaired figure.svg, re-exported figure.png, issues.json, result.json with case_id). Then the agent reads the detected issues and uses its semantic judgment to fix the wrong peak labels, sample names, PDF card numbers and legend colors, never altering the curve path data. Use when the task asks to self-check and repair an XRD figure package against its data.json.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **脚本先兜底，agent 再精修**：第一步必须运行 fix_figure.py 产出完整的四个交付物（result.json 兜底，防止被判"无完整解"）；第二步 agent 读检测结果，用语义能力真正修复标注。
2. **第 0 步先定位图稿包**：读 `/input/case.json` 找到图稿包目录（含 figure.svg + data.json）。脚本自动从 /input/case.json 读 case_id。
3. **曲线数据禁改**：修复只改 <text> 内容与颜色属性，<path d> 曲线数据一律不动，path 数量守恒。
4. **只修错误，保留正确**：对照 data.json 只改不一致的标注，正确元素不误报不误改；拿不准的不改并标 pending。
5. **失败也交付**：脚本退出码恒 0，任何时候 /app/output/ 下都有 result.json + issues.json。
6. **预算保护**：模型请求超 40 次或 600 秒即停止，脚本已产出的结果直接交付。

## 定位与约定
锁定子场景：约定双面板 XRD 图稿包的自查与修复。脚本负责机械检测 + 兜底产出，agent 负责语义精修。
- 脚本调用（平台约定）：`python3 fix_figure.py <图稿包目录> <输出目录>`
- 输入：`/input/case.json` + 图稿包（figure.svg + figure.png + data.json + tools/svg2png.py）。
- 工作区：`/app/work`；产物：`/app/output/`（figure.svg + figure.png + issues.json + result.json）。
- 脚本用 `find /skills /app -name fix_figure.py` 动态定位。

## 五步流程

### Step 0 — 定位图稿包与 case_id（1 次响应，必做）
读 `/input/case.json` 确定图稿包目录（含 figure.svg + data.json）。case.json 可能用 pkg_dir / figure_dir / materials 等字段指向；找不到就扫描 `/input` 下含 figure.svg 的目录。

### Step 1 — 脚本兜底产出（1 次脚本，必做）
```bash
python3 <skills>/scripts/fix_figure.py <图稿包目录> /app/output
```
脚本对照 data.json 机械检测并修复（峰位数值、PDF 卡片号），同时输出四文件兜底。

### Step 2 — 读检测结果（1 次响应，必做）
读 `/app/output/issues.json`，列出检测到的问题：峰位标签、样品名缺失、PDF 卡片号、图例颜色。

### Step 3 — 语义精修（1-3 次响应，必做）
针对 issues.json 里的问题，用语义判断真正修复 figure.svg：
- 峰位标签：把错误的 2θ 数值改成 data.json 里的正确峰位。
- 样品名：把混淆的样品名改成 data.json 的正确名。
- PDF 卡片号：把写错的卡片编号改成 data.json 的正确编号。
- 图例颜色：把与曲线对不上的图例颜色改成 data.json 映射的正确色。
**只改这些标注；path 曲线数据、正确的内容一律不动。** 改完覆盖写 /app/output/figure.svg。

### Step 4 — 重跑校验 + 交付（1 次脚本，必做）
```bash
python3 <skills>/scripts/fix_figure.py <图稿包目录> /app/output
```
再次运行让脚本重导出 PNG（与修复后 SVG 一致）并更新 issues.json/result.json。确认 path 守恒、PNG 重导出成功即交付。

## 输出（脚本自动生成，agent 精修后由脚本最终刷新）
- `/app/output/figure.svg`：修复后的矢量图
- `/app/output/figure.png`：重导出的位图（与 SVG 一致）
- `/app/output/issues.json`：逐项问题与修复报告
- `/app/output/result.json`：case_id + result + uncertainties + changelog

## 校验器会抓的错（fix_figure.py 内置）
1. figure.svg 不存在 → verdict=FAIL。
2. 曲线数据被改动（path 数量变化）→ verdict=FAIL。
3. PNG 重导出失败 → 回退复制原 PNG 并记录。

## 异常处置
| 场景 | 处置 |
|---|---|
| data.json 缺失 | 脚本仍跑，issues 记录"无 data.json"，只做结构检查 |
| svg2png.py 缺失 | 回退复制原 PNG，issues 记录"无法重导出" |
| 图稿包目录找不到 | 扫描 /input；仍找不到写 result.json status=input_error |
| 某标注拿不准 | 不改，标 pending，不误改正确内容 |

## 已知限制
- 仅限约定 XRD 双面板模板。
- 严禁修改实验曲线数据与正确数据位置。
- examples/ 为合成示意（虚构），非正式答案。
