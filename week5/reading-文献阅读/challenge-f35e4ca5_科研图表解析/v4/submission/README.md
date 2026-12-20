# chart2data v4 — 科研图表解析 Skill

> 面向「科研图表解析」固定案例：每个案例给 1 张原图（照片 / 示意图 / 数据图）和全部字面原表。
> v4 的定位是**减法版**：2 个脚本、4 步流程、SKILL 67 行；表格由脚本确定性逐字写入，Agent 只做必须看图判断的事，最后一条命令机检定稿。

## 1. 目标用户与验收标准

- **目标用户**：在受限预算（64 请求 / 900 秒 / 单响应 16384 token）内跑固定科研案例的 Agent；以及需要复核结构化解图结果的科研读者。
- **验收标准（全部满足即 pass）**：
  1. `case.json` 的 `organizer_supplied_scope` 里列出的每张图、每个表 id 在 `result.json` 都有对象且状态合法；
  2. 全部原表 `columns/rows` 与材料逐字一致（不换算、不补零、不重排；`missing` 保留）；
  3. 照片/示意图：定性描述 + 可见特征/标注 + `readings=[]`；数据图：轴（类型/单位）+ 系列 + 读数（带 `approx`/`reading_error`/来源定位）；
  4. 每条 claim 有 `kind/paragraph_id/quote/condition/location`，`quote` ≤40 字且能在材料或表格中逐字回证；
  5. `uncertainties` 四类数组 + `summary` 齐；`status` 与对象状态一致（清单对象全部有结论=`answered`）。
- 以上 5 条由 `scripts/check.py --finalize` 机械判定，`verification.verdict=pass` 即达标。

## 2. 依赖与安装

- 运行时：`python3`（3.8+，标准库即可，**零第三方依赖**；不使用网络、不写材料目录）。
- 安装：把本目录整体放到 `/skills/weekly-skill/`（Harbor 评测约定路径）。目录结构：

```
SKILL.md  README.md  SUBMISSION.md  worklog.md  GITHUB_URL.txt
scripts/prepare.py   scripts/check.py
examples/case.json   examples/material.json   examples/example-result.json
```

- 脚本定位（写进 SKILL.md，校验式回退，防串包/静默降级）：
  `SK=/skills/weekly-skill/scripts; [ -f "$SK/prepare.py" ] || SK=$(dirname "$(find /skills /app -maxdepth 6 -type f -name prepare.py 2>/dev/null | head -1)")`

## 3. 输入与输出

| 方向 | 路径 | 说明 |
|---|---|---|
| 输入 | `/input/case.json` | `output_contract`（五字段）+ `organizer_supplied_scope`（必做图清单、表 id 清单、任务口径） |
| 输入 | `/input/material.json` 等 | 材料正文、段落（`paragraph_id`）、字面表格（`columns/rows/caption`） |
| 输入 | `/input/artifacts/*.png` | 原图（照片/示意图/数据图） |
| 中间 | `/app/work/workorder.json` | prepare 产出：图片对象清单（含 sha256 对照）、表清单（found/missing）、段落索引（paragraph_id + 摘录） |
| 中间 | `/app/work/tables.ref.json` | prepare 从材料逐字抽出的表快照，供 check 做逐字比对 |
| 输出 | `/app/output/result.json` | 唯一交付物：五字段 + `status_reason` + `changelog` + `verification` |

`result.objects[]` 两种对象：

- 图片：`object_id, kind:"image", file, image_class(photo|schematic|plot|unknown), status(parsed|not_applicable|unreadable|unprocessed), qualitative, visible_features[], labels[], figure_caption, axes[], elements{}, readings[], gaps[], source_locator`
- 表格：`object_id, kind:"table", file, status, table{table_id,caption,columns[],rows[][],n_data_rows,missing_cells,source_file,locator,structure_notes}, gaps[]`

`claims[]`：`claim_id, text, kind(reported|inferred|not_determinable), paragraph_id, quote, condition, location`（finalize 自动补 `source_id`/`evidence` 别名，对齐平台契约措辞）。
`uncertainties`：`unreported / unverifiable / conflicts / human_review`（条目 `{item, where, why}`）+ `summary`。

## 4. 快速上手（四步）

```bash
SK=/skills/weekly-skill/scripts
# Step 0 骨架：表逐字写入，图片待解析
python3 "$SK/prepare.py" --case /input/case.json --input-root /input --out /app/work --result /app/output/result.json
# Step 1 看图：按图型填图片对象（photo/schematic→not_applicable+定性；plot→axes+readings）
# Step 2 写 claims（quote ≤40 字逐字引文、condition、location）与 uncertainties
# Step 3 定稿：机检 → 按 problems 修 → 再跑到 verdict=pass
python3 "$SK/check.py" --result /app/output/result.json --case /input/case.json --work-dir /app/work --input-root /input --finalize
```

`--finalize` 做什么（只做机械整理，不编造内容）：
- 补齐 claims 别名（`source_id↔paragraph_id`、`quote↔evidence`）；
- 定 `status`：仍有 `unprocessed` 对象 → `partial` 并写 `status_reason`；清单对象全部有结论而 `status=partial` → `answered`（原理由挪进 `uncertainties.unreported` 留痕）；`answered` 但仍有 `unprocessed` → 改回 `partial`；
- 重算 `object_inventory`；把 `verification{verdict,problems,warnings,gates,counts,quotes_backverified}` 写回 `result.json`。

## 5. 最小自检清单（在仓库 `examples/` 上逐条实测，全部退出码 0）

```bash
python3 scripts/prepare.py --case examples/case.json --input-root examples --out /tmp/w4ex --result /tmp/w4ex/skeleton.json
# → images=2 tables=1/1，S01-P002 3 列×3 行 missing_cells=2 已逐字写入，paragraphs=4
python3 scripts/check.py --result /tmp/w4ex/skeleton.json --case examples/case.json --work-dir /tmp/w4ex --input-root examples
# → verdict=fail（仅 1 条：claims 为空——骨架本来就没有 claims），status=partial
python3 scripts/check.py --result examples/example-result.json --case examples/case.json --work-dir /tmp/w4ex --input-root examples --finalize
# → verdict=pass status=answered objects=3（parsed 2 / not_applicable 1）claims=3 引文回证=2/2 表逐字=enforced
```

负例实测（改坏通过版 `result.json` 后应报 fail，退出码仍 0）：
改表格单元 → `表与原表不逐字一致`；编造引文 → `无法在材料/表格中逐字回证`；删 `condition` → `缺 condition`；照片写读数 → `写了 1 条 readings`；删 `axes` → `缺 axes 清单`；引文 >40 字 → `quote 超过 40 字`；`legend` 改一项 → `legend 与 series 不一致`；series 改名 → `没有任何读数`；轴去单位 → `缺 units`；行数删一行 → `表与原表不逐字一致`。

## 6. FAQ

- **为什么表格不让模型抄？** 表格是机械项：模型誊写会漏行、改格式、四舍五入。v4 由 `prepare.py` 直接写进 `result.json`，0 模型请求、100% 逐字；`check.py` 用 `tables.ref.json` 抓任何对 `columns/rows` 的改动（实测改一个单元即 FAIL）。
- **图是照片/示意图怎么办？** 按题面修订 v2：照片/示意图没有定量对象时明确不适用。v4 要求 `status=not_applicable` + `qualitative` + `visible_features`（或 `labels`），`readings=[]`；写任何读数即 FAIL。
- **`status` 谁定？** Agent 给初值，`--finalize` 按对象状态机械定：清单对象全部有结论=`answered`；有 `unprocessed`=`partial`。`partial` 不用于暗示「论文其他未给图片」缺项——那些只进 `uncertainties.unreported`。
- **为什么 `claim` 有 `paragraph_id` 又有 `source_id`？** 任务卡要求 `paragraph_id`、原文短引文和条件；平台契约措辞是 `kind/evidence/source_id/location`。v4 规范字段是 `paragraph_id/quote`，finalize 自动补 `source_id/evidence` 别名，两边措辞都满足。
- **引文怎么算「逐字」？** 空白归一化 + 小写后做子串匹配，比对来源=材料原文（json/md/txt）+ result 内表格单元。引文 ≤40 字（归一化后）。

## 7. 限制

- 纯标准库、不联网；不解析 PDF 中没有文本层的图；不做 OCR（无 tesseract 时）。
- 像素读数依赖模型视觉，`approx:true` 与 `reading_error` 必须如实标注；误差线/显著性只记「有/无 + 图中可辨文字」，不反推数值。
- 表格逐字保留，不做单位换算、不补零、不重排；未标单位≠无量纲。
- `prepare.py` 只从材料 JSON 抽表（`rows/data/values` + `columns/header/headers`，或 `table` 包裹）；工单表 id 找不到时标 `unreadable` 并列进 `uncertainties.unreported`，不构造。
- 只把「已给像素的图 + 清单内全部原表」当作必做对象；未给像素的图注只列缺口。

## 8. 失败处理

| 失败情形 | 脚本行为 | 交付状态 |
|---|---|---|
| `case.json` 读不进 | `prepare` 落 `status=input_error` 骨架，退出码 0 | `input_error` + `status_reason` 指明人工接管位置 |
| 图片文件缺失/sha 不一致 | 对象仍建（待解析）；workorder 记 `exists=false`/`sha256_match=false`；骨架 `uncertainties.unreported` 登记 | 由 Agent 按 unreadable 处理 |
| 表 id 在材料里找不到 | 对象 `status=unreadable` + `gaps`；`uncertainties.unreported` 登记 | 不阻塞 answered |
| 图读不出（裁剪/过曝/无刻度） | 对象 `status=unreadable` + `gaps` 写原因 | 不编数据 |
| 预算过半未完成 | 保留当前 `result.json`，直接跑 `--finalize` → `partial` + `status_reason` 列未解析对象 | 盘上始终有合法交付物 |
| 机检 FAIL | `check.py` 列 `problems`（含期望值提示），退出码仍 0；修完重跑 | `verification.verdict=fail` 如实写入 |
| 脚本参数写错 | 宽松 argparse：打印用法，退出码 0 | 不中断交付 |

## 9. 复用

- `prepare.py` / `check.py` 不写死任何案例内容：对象集来自 `case.json` 的 `organizer_supplied_scope`（缺省时发现式扫描图片与带 id 的表）；换一套图表材料只改 `input-root`。
- `examples/example-result.json` 是字段形状模板：photo + plot + 1 张表 + 3 条 claims + 4 类 uncertainties，可直接复制改内容。
- 可直接移植到同类「读图 + 读表 + 回证」任务（如材料解析、表格抽取验收），只需替换 `image_class` 的图型规则与 `claims` 的字段要求。

## 10. 版本与来源

| 版本 | 改动 | 本队平台分（xingyao） |
|---|---|---|
| 第4期旧包 | chart2data v1：build_workorder / chart_check / schema_guard / metrics_embed / gain_probe | 71328 = **72.3333**（11-12，harness=WorkBuddy，非本期可比口径） |
| v1（第5期） | 原包重提 | 141374 = pending_review 0.0（未出分，未计次） |
| v2 | 剔二进制与非法目录、补 SUBMISSION.md、校验式 find | 171052 = **62.0**（outcome=partial） |
| v3 | 新增 material_extract.py / img_probe.py、修表格假阳性、gain 边界自测 6/6 | 172500 = **62.0**（与 v2 同分；v3 相对 v2 总分零变化） |
| **v4（本版）** | **7 脚本→2 脚本；表格改由 prepare 直接逐字写入；SKILL 142→67 行；claims 补 condition/paragraph_id；删增益层运行时自测；photo/schematic 分档规则** | 待提交 |

- 同题窗口参考（12-02 起，n=34）：均值 67.3，最高 79.6667；同 harness（workbuddy-agent + glm-5.3-flash）全站 5 次：69.33 / 65.0 / 64.33 / 62.0 / 62.0。
- 来源：全部为自写脚本与自造示意数据（`examples/` 为合成示意，**非正式答案**）；不预置正式案例结果、不改题面、不写凭证。v4 不内置运行时增益自测，增益由平台「基础 Agent vs Skill Agent」对照产生。
