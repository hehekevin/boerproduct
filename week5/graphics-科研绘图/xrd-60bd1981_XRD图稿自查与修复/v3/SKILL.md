---
name: xrd-figure-fix
description: Fix an XRD figure package (double-panel template) by first reading the data.json and figure.svg, identifying each wrong annotation (peak position labels, sample names, PDF card numbers, legend colors) with XRD domain judgment, then applying the decided fixes via the helper script fix_figure.py, which performs only deterministic replacements and exports the PNG. The script never guesses the data schema; the agent reads the actual data.json and figure.svg and tells the script exactly what to change. Outputs fixed figure.svg, re-exported figure.png, issues.json and result.json. Use when the task asks to self-check and repair an XRD figure package against its data.json.
---

## 核心分工（最重要，先读）
- **Agent 是判断大脑**：Agent 自己读 `data.json`（对照基准）和 `figure.svg`（当前标注），用 XRD 知识逐项判断哪里错了、该改成什么。Agent 不依赖脚本去"智能识别"错误。
- **脚本是执行的手**：`fix_figure.py` 只做确定性的操作——按 Agent 给出的修复指令精确替换、调 svg2png 重导出 PNG、写 issues.json 和 result.json。脚本**不猜测 data.json 的字段结构、不自行判断对错**。

## 强制执行协议（最高优先级）
1. **第 0 步先读输入**：第一个动作是找到并完整读入图稿包里的 `data.json` 和 `figure.svg`。找不到就穷举定位。
2. **Agent 亲自判断，不靠脚本猜**：每一处修改都必须由 Agent 读原文后判断；脚本只执行 Agent 已决定的替换。
3. **曲线数据禁改**：`<path d="...">` 曲线数据、正确的位置和内容一律不动，只改错误的标注（text 文本、颜色属性）。
4. **只修错误，保留正确**：拿不准的不改，标进 issues 的待复核；严禁误改正确元素。
5. **失败也交付**：任何时候 /app/output/ 下都要有 result.json；脚本退出码恒 0。
6. **预算保护**：模型请求超 44 次或 700 秒即停止，用已有成果收尾。

## 五步流程

### Step 1 — 定位并读入图稿包（必做，第一个动作）
图稿包包含 `figure.svg`、`figure.png`、`data.json`、`tools/svg2png.py`。
定位方法（按顺序试）：
1. 读 `/input/case.json`，看是否有指向图稿包目录的字段（如 pkg_dir / figure_dir / materials / input_dir）。
2. 用命令穷举：`find / -name "data.json" 2>/dev/null`、`find / -name "figure.svg" 2>/dev/null`，找到含这四件套的目录。
3. 用 `ls -R /input /app 2>/dev/null` 查看目录结构。
找到后，完整读入 `data.json` 和 `figure.svg` 的内容。

### Step 2 — 理解 data.json（对照基准）
读 data.json，搞清楚它提供了什么正确信息。常见是：样品名列表、每个峰位的 2θ 值、PDF 标准卡片编号、图例（样品→颜色）映射。**以实际读到的字段为准**，记录下所有"正确值"。

### Step 3 — 逐项对照 figure.svg，找出错误（Agent 亲自判断）
通读 figure.svg，逐项核对：
- **峰位标签**：SVG 里 text 标注的 2θ 数值，与 data.json 的峰位是否一致？
- **样品名**：SVG 里 text 里的样品名，与 data.json 的样品名是否一致（有无混淆）？
- **PDF 卡片编号**：SVG 里标注的 PDF# 编号，与 data.json 是否一致？
- **图例颜色**：SVG 里图例的 fill 颜色，与 data.json 的样品→颜色映射是否一致（有无对不上）？
把每个错误记下来：{元素类型, 原文, 应改成, 依据}。

### Step 4 — 生成修复指令并执行（Agent 定方案，脚本执行）
把 Step 3 确定的修复写成一个 `fixes.json`（放到图稿包目录或 /app/work）：
```json
{"text_fixes":[{"old":"25.5","new":"20.5"}], "color_fixes":[{"old":"#00ff00","new":"#ff0000"}]}
```
然后调用脚本执行：
```bash
python3 <skills>/scripts/fix_figure.py <图稿包目录> <输出目录> --fixes /app/work/fixes.json
```
脚本按指令精确替换（只替换 Agent 明确给出的 old→new），调 tools/svg2png.py 重导出 PNG，写 issues.json 和 result.json。

### Step 5 — 核对交付（必做）
确认 /app/output/（或图稿包目录）下四件齐全：figure.svg、figure.png、issues.json、result.json。核对曲线 path 未变、PNG 与 SVG 一致、修复记录与实际改动相符。

## 输出文件
- `figure.svg`：修复后的矢量图
- `figure.png`：重新导出的位图
- `issues.json`：逐项 {元素, 原文, 修复后, 依据, 状态}
- `result.json`：{case_id, status, fixes, issues}

## 异常处置
| 场景 | 处置 |
|---|---|
| 找不到图稿包 | 穷举 find 定位；仍找不到写 result.json status=input_error 并说明 |
| data.json 字段不认识 | 以实际读到的内容为准，如实记录正确值，不臆造 |
| 某处拿不准 | 不改，标待复核 |
| svg2png.py 缺失 | 记 issues，PNG 无法重导出则标 partial |

## 已知限制
- 只处理约定 XRD 双面板模板，不扩展任意图修复。
- 严禁改实验曲线数据（path d）和正确位置。
- 脚本只执行 Agent 决定的替换，不自行判断对错。
