---
name: academic-paper-translate
description: Bilingual academic paper translation skill with glossary-enforced terminology consistency, paragraph-level source-target alignment, and verifiable output. Use when the task requires translating a scientific paper or a specified section range into Chinese, producing a bilingual paragraph-by-paragraph document, a locked terminology table, and an evidence-traceable result.json. Trigger on tasks mentioning 文献翻译, bilingual translation, 术语表, 双语对照, or when /input/case.json contains translation output_contract fields.
---

## 强制执行协议（最高优先级，先读本节再执行流程）

1. **第 0 步先落骨架**：读完 `/input/case.json` 与题面，第一个写盘动作是写 `/app/output/result.json` 骨架：`case_id` 取自 case.json，键名按 `output_contract` 逐字段生成（未完成值填 `unknown`/`[]`，不省略键），`status` 先填 `partial`。此后该文件任何时刻必须存在且 JSON 可解析。
2. **字段一个不缺**：最终 result.json 含 `output_contract` 全部键；确实无法产出时保留键并填 `unknown`/`[]`/说明，原因写入 `uncertainty`，不编造数据。
3. **广度优先**：先让全部要求的产物以最小合格版本落盘（bilingual.md / glossary.csv / result.json），再加深高价值段；禁止在单一产物上耗尽预算。
4. **预算保护**：模型请求已用超过 48 次或运行超过 700 秒，立即停止新增翻译，用现有结果装配收尾，未译段标 `[!UNTRANSLATED: 预算用尽]` 并列入 `uncertainty`。
5. **退出码恒 0**：所有校验脚本任何路径退出码恒 0（结论看 JSON 的 `verdict`/`problems`），失败也写盘、也交付；`--strict-exit` 仅在人工需要非零码时显式加。
6. **自检不过先修再交**：交付前跑 `verify_alignment.py`，`verdict=fail` 先按 `problems` 修译文/术语表/result，再重跑；确实修不了的写入 `uncertainty` 并把 `status` 如实降为 `partial`。
7. **增益层降级**：预算将尽时跳过 `gain_probe.py` 全量自检，在 result.json 写 `gain_evidence: {"available": false, "reason": "budget_exhausted"}`，不得手写或虚构增益数字。
8. **不预置答案、不虚构记录**：提交包内示例均为「示意，非正式结果」；不写分数、账号、凭证；不改题面。

## 0. 契约速览

- 输入：`/input/case.json`（`case_id`、材料、`output_contract`）+ `task.md` + 论文 PDF/文本。
- 输出（`/app/output/`）：`bilingual.md`（段落双语对照）、`glossary.csv`（锁定术语表）、`result.json`（结构化结果）、`verification.md`（核验报告与人工清单）。
- `result.json` 至少 11 键：`case_id, task_type, status, status_reason, source_info, outputs, stats, verification, uncertainty, change_log, notes`；`status ∈ success/partial/failed/blocked`。
- 单元号：正文 `P001` 连续无缺号（校验器按 `P\d+` 识别，`P1` 亦可）、图注 `F01`、表 `T01`、公式 `E01`、文献 `R001`；定位 `p{页}c{栏}p{段序}`，跨页合并写区间 `p2c2p6-p3c1p1`。
- 标记：`[!UNCLEAR: 原因]`、`[!UNTRANSLATED: 原因]`、`[指代: xxx]`；占位符 `⟪…⟫`。

## 1. 五步流程（前两步读文件、后三步写盘）

**S1 输入识别**：读 `/input/case.json` 记录 `case_id` 与 `output_contract` 字段清单；读 `task.md` 确认翻译范围（全文或指定区间，未指明默认全文并注明假设）；落 result.json 骨架（协议 1）。

**S2 文本获取**：PDF 用平台 pdf-text-tool 提取文字层，逐页存 `/app/work/src/page_NN.txt`；单页可读字符 <100 或乱码多则改用 ocr-tool 并记 `text_source: ocr`；公式/表格为图片不猜，留占位并登记 `uncertainty`；纯文本直接按行读入；中英混杂只译目标语言部分并在 NOTE 说明。

**S3 分段与术语**（脚本辅助，不占模型请求）：
1. 切分翻译单元（标题/摘要/章节标题/正文段/图注/表头/公式行/文献条目），输出 `/app/work/segment_map.csv`（列 `unit_id,kind,location,src_text`）。
2. 跨页跨栏：上页末句未以终止标点收尾且下单元以小写或连字符开头则合并，定位写区间。
3. 术语表 `/app/work/glossary.csv`（列 `term_en,term_zh,variant,category,first_location,status,note`，模板 `resources/terminology-template.csv`）：抽 15–40 条，确定译名者 `locked`，无把握者 `pending`（首次出现括号保留英文并入 uncertainty）；缩写首次写「中文全称（英文全称, ABBR）」；**锁定后只注入该表，不现场改译**。
4. 自查：核对章节间段数与文献连续编号，缺号立即回查原文补译。

**S4 分批翻译**（约 8–12 次模型请求，每批 3–6 段）：每批注入 locked 术语子集（`term_en => term_zh`）、上一段末尾约 80 字符上下文（仅理解指代，不输出）、保护规则（公式/引用/图表编号/数字+单位先换 `⟪…⟫` 占位，译文后原样回填）。译文规则：逐段直译、保持句界、不并段不拆段；保留否定与限定（only/at least/up to/approximately/may）；指代不明补所指并标 `[指代: xxx]`；译不准出最佳译文并追加 `[!UNCLEAR: 原因]`，禁止静默省略。每批返回立即回填并写 `/app/work/bilingual_draft.md`；失败重试 1 次，仍失败保存已完成部分、`status=partial` 并在 `change_log` 记原因。

**S5 装配、核验与回写**（脚本，不占模型请求）：
1. 装配 `/app/output/bilingual.md`（元信息头 + 按段号正文 + 文末未译/存疑清单）。
2. 跑核验并回写：
```bash
python3 scripts/verify_alignment.py --bilingual /app/output/bilingual.md \
  --glossary /app/work/glossary.csv --result /app/output/result.json --emit-into
python3 scripts/gain_probe.py --bilingual /app/output/bilingual.md \
  --glossary /app/work/glossary.csv --result /app/output/result.json --emit-into
```
3. `--emit-into` 把 `verification_auto`（verdict/gates/checks/counts/stats/problems）与 `gain_evidence` 写入 result.json；`--sync-booleans` 可按实测回填 `verification` 布尔，仅在确需时用。
4. 按 `problems` 修译文/术语表/result，重跑直到 `verdict=pass` 或问题全部如实登记。
5. 写 `/app/output/verification.md`：核验结论、未通过项处置、人工复核清单（pending 术语、`[!UNCLEAR]`、OCR 低置信行、图片公式）。

## 2. 双语文件格式

```
### P001 | p1c1p1 | title
SRC: 原文……
TGT: 译文……
NOTE: 译法依据（术语依据 / 语序调整 / 占位符回填说明）
```
`### id | location | kind` 头行 + `SRC:`/`TGT:`/`NOTE:` 续行；同一单元 SRC/TGT 只出现一次，续行直接换行书写。

## 3. C1–C11 机械核验（`verify_alignment.py`，逐项输出 `{id,item,expected,applied,match,note}`）

| 检查 | 内容 | 闸门 |
|---|---|---|
| C1 | 段号唯一、正文 P 连续无缺号、TGT 非空或标 `[!UNTRANSLATED]` | alignment_complete |
| C2 | 单元头 `id\|location\|kind` 完备、SRC 非空、单元数 >0 | alignment_complete |
| C3 | locked 术语：SRC 含 `term_en` 的单元 TGT 必含 `term_zh`；禁用变体零命中；算一致率 | glossary_enforced |
| C4 | 术语表自洽：`term_en` 不重复、locked 必有译名、变体≠译名、status ∈ locked/pending | glossary_enforced |
| C5 | SRC 数字（小数/百分数，忽略千分位逗号）逐段在 TGT 出现 | relation_fidelity |
| C6 | SRC 数字后的单位符号（% °C mg/L mS/cm…）在 TGT 出现 | relation_fidelity |
| C7 | 交叉引用 Fig./Table/Eq./Section/Ref. 在 TGT 有对应标签（图/表/式/节/文献） | relation_fidelity |
| C8 | 否定（not/no/never/without/fail to…）与限定（only/at least/up to/about/may…）有中文对应 | relation_fidelity |
| C9 | `⟪…⟫` 占位符残留（TGT 有而 SRC 无） | relation_fidelity |
| C10 | TGT 的 `[!UNCLEAR]`/`[!UNTRANSLATED]`/`[指代]` 已在 `result.uncertainty` 登记 | traceable_result |
| C11 | result 契约齐全、case_id 一致、status 合法、stats 三计数与双语复算一致、verification 自述不虚报 | traceable_result |

- 闸门四态：`enforced`（全过）/`failed`/`partial`（部分检查被关）/`skipped_ablation`（整闸门关闭）。
- 退出码恒 0；`--json` 打印报告，`--out report.json` 存盘；`--mode segment|glossary|numbers|placeholders|result` 单组自查；`--ablate all` 仅用于机制消融自检（关闭 C3/C4）。
- `gain_probe.py`：同输入 full 臂 vs `--ablate all` 臂 + 19 类污染注入 + 11 项边界（空文件/缺文件/坏 JSON/未知参数/`--strict-exit`/`--mode` 子集），`--emit-into` 写 `gain_evidence`；`verdict=pass` 才算通过。

## 4. 异常处置

| 情形 | 处置 | status |
|---|---|---|
| 文字层缺失 | ocr-tool，记 `text_source: ocr`，低置信行入 uncertainty | 可 success |
| 扫描件模糊不可读 | 可读页照常，不可读页留段号、TGT 写 `[!UNTRANSLATED: 原文不可读]` | partial |
| 公式/表格为图片 | 留占位与图号不猜，入 uncertainty | 可 success |
| 参考文献无法解析 | 保留原文不译并标说明 | 可 success |
| 原文残缺 | 照抄残缺部分并标 `[!UNCLEAR: 原文残缺]` | 可 success |
| 中英混杂 | 译英文、留中文、NOTE 说明 | 可 success |
| 翻译请求失败 | 重试 1 次，仍失败保存已完成部分并记 change_log | partial |
| 预算将尽 | 停止新增翻译，装配+核验收尾，未译段如实列出 | partial |
| 材料缺失/不可读 | 写 result.json 说明原因与可接管位置，不猜内容 | failed/blocked |

## 5. 最小调用示例（示意，非正式案例结果）

```bash
python3 scripts/verify_alignment.py \
  --bilingual examples/bilingual.md --glossary examples/glossary.csv \
  --result examples/result.json --case examples/example-case.json --json
# -> verdict=pass, 11/11, 4 闸门 enforced, 术语一致率 1.0（9/9）
python3 scripts/gain_probe.py --json   # 默认读 examples/；full vs 消融 19/19 vs 15/19，边界 11/11
```
示例产物在 `examples/`（`example-case.json`/`bilingual.md`/`glossary.csv`/`result.json`），均标「示意，非正式结果」。

## 6. 已知限制与维护

- 纯标准库、零第三方依赖；沙箱命令一律 `python3`。
- 术语按英文子串（大小写不敏感）匹配，词形变化（复数/派生）可能漏配；否定/限定为启发式词表，同义改写可能漏报或误报，以 `verification.md` 人工复核清单兜底。
- 数字/单位检查跳过 `[!UNTRANSLATED]` 单元（由 C10/C11 管）；公式内容不解析，只比对符号与编号。
- 机制消融只证明「关掉术语强制后校验器确实少拦一类缺陷」，不等于平台基础 Agent 白板对照。
- 维护：改术语表列名须同步 `load_glossary` 与 `resources/terminology-template.csv`；新增检查项须在 `GATES` 与 `check_*` 同步登记并更新本表；版本号写在各脚本头部 `VALIDATOR`/`VERSION`。
