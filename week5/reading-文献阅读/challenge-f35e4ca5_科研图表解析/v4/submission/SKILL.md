---
name: chart2data
description: 科研图表解析技能：读 case.json 工单（1 张原图 + 全部原表）→ 脚本一条命令把材料原表逐字写入 /app/output/result.json 骨架 → 看图按图型补全（照片/示意图定性记 not_applicable，数据图标定读数）→ 补 claims（逐字引文+条件+定位）与 uncertainties → 脚本一条命令机检定稿。Use when the task asks to parse scientific figures/tables from supplied material into structured data with evidence and uncertainty.
---

# chart2data — 科研图表解析（脚本落骨架 · 看图补图 · 机检定稿）

## 0. 铁律（按序遵守）

1. **先落骨架**：Step 0 一条命令写出 `/app/output/result.json`（全部原表已由脚本逐字写入、图片对象待解析）；之后任何一步失败，盘上都有合法交付物。
2. **逐段写盘**：每填完一个图片对象或一批 claims 立刻写回 result.json（单次写入 ≤1500 字，防 16384 token 截断）。
3. **预算**：64 请求 / 900 秒。用掉 40 次请求或 600 秒时停止展开，直接跳到 Step 3 定稿。
4. **退出码恒 0**：两个脚本任何路径都返回 0；成败只看输出里的 `verdict` / `problems`，绝不因非 0 退出码中断交付。
5. **失败也交付，绝不编造**：输入读不进→保留 input_error 骨架；对象读不出→status=unreadable 并在 gaps 写原因；不编数值、不编引文、不构造未给像素的内容。

## 1. 契约与路径

- 输入：`/input/case.json`（`organizer_supplied_scope` 给出必做对象：图 + 表 id）、材料文件（如 `material.json`、`artifacts/*.png`）、`task.md`。
- 输出：`/app/output/result.json`，顶层五字段原样保留：`case_id / status / result / claims / uncertainties`（另含 `status_reason`、`changelog`、`verification`）。
- `status ∈ answered | partial | insufficient_evidence | input_error`。`partial` 只表示**已给对象尚未解析完**，不用于暗示「论文其他未给图片」缺项（那些只进 uncertainties.unreported），也不因未给像素而标 partial。
- 命令一律 `python3`（零第三方依赖，Python 3.8+ 标准库）。脚本定位（校验式，防串包）：
  `SK=/skills/weekly-skill/scripts; [ -f "$SK/prepare.py" ] || SK=$(dirname "$(find /skills /app -maxdepth 6 -type f -name prepare.py 2>/dev/null | head -1)")`

## 2. 四步流程

### Step 0 — 骨架（1 条命令，必做）
```bash
python3 "$SK/prepare.py" --case /input/case.json --input-root /input --out /app/work --result /app/output/result.json
```
产出 `result.objects[]`：表格对象已由脚本逐字写入（status=parsed；**不要改 columns/rows**，可补 `structure_notes`）；图片对象 status=unprocessed 待你解析。`/app/work/workorder.json` 含 `images[]`（路径、sha256 对照）与 `paragraphs[]`（paragraph_id + 原文摘录：claims 照此抄 id 与引文）。

### Step 1 — 看图（1–2 次响应）：按图型填图片对象
读 workorder 的 `images[]` 与材料里的图注，打开图看**实际像素**，判定 `image_class`（不照抄领域/图型旧标签）：
- `photo`：`status:"not_applicable"`（定量不适用）；`qualitative` 写画面主体与可见构件；`visible_features` 列可见特征（≥1 条）；`labels` 写图中标注文字（逐字，可空）；`figure_caption` 写材料图注原文（可空）；`gaps` 列图注提到但未给像素的内容。
- `schematic`（剖视/示意）：同 photo；`labels` 逐字列标注文字及指向关系。
- `plot`：`status:"parsed"`；`axes` 每轴 `{name, scale:"linear|log", start, step, end, units}`，无单位写 `unit_not_labeled:true`（不得当无量纲）；`elements.series` 图例逐字，`legend` 有则须与 series 一一对应；`readings` 每系列至少首/中/尾 3 点（点数不足给全部），每点 `{label:"系列@x值", x, y, units, approx:true, reading_error:"±半格", how:"…", source_locator:"…"}`；`error_bars / significance / scale_bar / subplots` 有则记。
- 读不出：`status:"unreadable"` + `gaps` 写原因。`readings` 始终保留数组：photo / schematic 必须为 `[]`（写了就是编造数据）。

### Step 2 — claims 与 uncertainties（1 次响应）
`claims` 每条：`{claim_id, text, kind, paragraph_id, quote, condition, location}`
- `kind`：图中/表中直接可读=`reported`；推断=`inferred`；读不出=`not_determinable`（`quote` 可为空字符串）。
- `quote`：≤40 字，必须能在材料原文或表格里**逐字**找到（空白归一化后比对）；`paragraph_id` 从 workorder.paragraphs 抄（表格引文可用表 id）；`condition` 写成立条件（无则写「未报告条件」）；`location` 如 `Fig.1 / Table C01-P003 / material.json C01-P060`。
- 有已解析/不适用对象时至少 1 条 claim。
`uncertainties`：`{unreported:[], unverifiable:[], conflicts:[], human_review:[], summary:"…"}`；条目用 `{item, where, why}`。图注有而无像素的图、未报告的误差、原表 missing 都进 `unreported`；`summary` 必填。

### Step 3 — 定稿（1 条命令，可重复跑）
```bash
python3 "$SK/check.py" --result /app/output/result.json --case /input/case.json --work-dir /app/work --input-root /input --finalize
```
- 逐条修 `problems` 再跑，直到 `verdict=pass`。
- `--finalize` 自动：按对象状态定 `status`（清单对象全部有结论→answered；仍有 unprocessed→partial 并写 status_reason）；重算 `object_inventory`；补齐 claims 的 `source_id`/`evidence` 别名；写入 `verification`。**不会替你编内容**：表被改动、缺 quote、plot 缺轴 只报问题。

## 3. check.py 会抓的错
对象漏/重；status / image_class 非法；photo/schematic 写了 readings 或缺定性描述；plot 缺 axes / 缺 units / 读数缺 approx、units、reading_error、how、source_locator；series 与 legend 不一致；读数系列与声明 series 不一致；表 columns/rows 与原表不逐字一致（或行数被改）；claims 缺字段（text/kind/paragraph_id/quote/condition/location）或 quote 超 40 字 / 无法逐字回证；uncertainties 缺类或缺 summary；inventory 与实际不符。

## 4. 最小示例（合成示意，非正式答案）
`examples/` 下有 case.json / material.json / example-result.json（photo + plot + 1 表 + 3 claims）：
```bash
python3 scripts/prepare.py --case examples/case.json --input-root examples --out /tmp/w4ex --result /tmp/w4ex/skeleton.json
python3 scripts/check.py --result examples/example-result.json --case examples/case.json --work-dir /tmp/w4ex --input-root examples --finalize
```

## 5. 已知限制
- 不联网，只依据包内材料；表格数字与表头逐字保留、不换算不重排；未标单位≠无量纲；不凭物理直觉改原表或交换列。
- 只有已给像素的图是必做对象；未给像素的图注列进 gaps / uncertainties.unreported，不构造点、轴、误差线或原数据。
- 像素读数依赖模型视觉，读数一律带 `approx` 与 `reading_error`；近似读数无回证时进 `human_review`。
- 不内置运行时增益自测（v2/v3 曾内置，实测对平台分无影响）；验证由 check.py 机检 + 平台对照完成。
