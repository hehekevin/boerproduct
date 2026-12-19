---
name: academic-paper-translate
description: Deterministic, verifiable pipeline for translating scholarly papers (PDF or plain text) into Chinese paragraph-by-paragraph. Handles text extraction, paragraph/figure-caption/table-caption/equation/reference segmentation with stable unit IDs (P/F/T/E/R) and page-column locations, cross-page paragraph merging, locked terminology glossary (candidates → lock → audit) with forbidden-variant enforcement, placeholder protection and restoration for numbers/citations/cross-references, bilingual document assembly, a contract-driven result.json, and an ablation-capable 14-check validator (C1–C14) plus gain evidence probe. Every translated unit is re-checked against its source for coverage, locked terms, numbers/units, citations, negation/limitation words and leftover placeholders; unclear text is flagged instead of guessed. Pure Python standard library; deterministic steps cost zero model requests. Use when a task asks to translate a paper or section range into Chinese, build a bilingual aligned document, maintain a terminology table, or when /input/case.json has translation-related output_contract fields.
---

# 学术文献翻译（academic-paper-translate v2）

## 强制执行协议（最高优先级，先读本节）

1. **第 0 步先落骨架**：读完 `/input/case.json` 与 `task.md` 后，第一个落盘动作是跑 `build_skeleton.py`，写含 `case_id` + `output_contract` 全字段的 `/app/output/result.json`；此后 result.json 必须始终存在且可解析。
2. **确定性步骤交脚本，模型只做翻译判断**：提文本、分段、术语候选、术语锁定校验、占位符保护/回填、双语组装、契约字段补齐、14 项复核，全部由纯标准库脚本完成（0 模型请求）；模型只负责「决定术语译名」与「按批翻译」两件事。
3. **锁定即约束**：`glossary.csv` 中 `status=locked` 的术语，译文必须使用 `term_zh`，禁用 `variant` 列出的写法（分号分隔）；无把握的术语标 `pending`，不得悄悄改成 locked。
4. **保护制即硬约束**：`protect` 阶段把数字/单位、文献引用、图表公式编号替换为 `⟪N..⟫/⟪C..⟫/⟪R..⟫/⟪E..⟫` 占位符；翻译时占位符必须原样保留在译文中（不得改写、不得漏、不得自造），由 `restore` 统一回填原值。
5. **不猜、不并、不编**：公式（equation）与参考文献条目（reference）原样保留不翻译；指代不明写 `[指代: xxx]`，原文不清写 `[!UNCLEAR: 原因]`，并在 `result.uncertainty` 中按 unit_id 登记；缺译文写 `[!UNTRANSLATED: 原因]`，status 降为 `partial`。
6. **失败也交付、预算保护**：扫描件/无文字层不 OCR 不编造，标 `no_text_layer`；脚本退出码恒 0，判据看 `validator_verdict`；模型请求 >48 次或 >700 秒时停止新增翻译，用现有结果完成 result.json。

## 交付物（都在 /app/output）

| 文件 | 说明 |
|---|---|
| `result.json` | case_id + output_contract 全字段 + status/source_info/outputs/stats/verification/uncertainty/change_log + validator_verdict/self_check/gates/gain_evidence |
| `bilingual.md` | 逐单元双语对照：`### <unit_id> \| <location> \| <kind>` + `SRC:` + `TGT:` + `NOTE:` |
| `glossary.csv` | 术语表：`term_en,term_zh,variant,category,first_location,status,note` |
| `verification.md` | 人工可读的复核报告（14 项结果、问题清单、gates） |

## 七步流程

脚本目录记为 `<skills>/scripts`，工作目录 `/app/work`。

### Step 0 — 落骨架（必做）
```bash
python3 <skills>/scripts/build_skeleton.py --case /input/case.json \
  --input-root /input --out /app/output/result.json --work-dir /app/work
```
- `output_contract` 兼容 dict / 字段名 list / `fields|required_fields`；缺失时回退默认 10 键并在 `change_log` 记录。
- 材料自动发现（优先 PDF，其次 txt/md），写 `work/ledger.json`（契约字段台账、材料路径、text_source）与 `work/skill_marker.json`。

### Step 1 — 文本获取与分段（必做）
```bash
python3 <skills>/scripts/segment_units.py --input-root /input --work-dir /app/work
```
- PDF 走 `pdf_text.py`（ToUnicode CMap、Flate/LZW/ASCII85，逐页 `/Contents`），txt/md 按 `--- page N ---` 分页；纯页码与跨页重复页首/页尾带剔除并计数 `hf_removed`。
- 双栏页判定（≥6 行、左右各 ≥3、中缝分明）后按左栏→右栏重排；标题/章节（英中编号标题）/图注（Figure/图）/表注（Table/表）/公式行/参考文献自动分类。
- 单元编号：正文段落 `P001…`、图注 `F01…`、表注 `T01…`、公式 `E01…`、参考文献 `R001…`；定位 `p<页>c<栏>p<页内序>`；跨页未完结段落自动合并（定位写区间）。
- 产出 `work/units.json`（含 source/text_source/chars/header_footer_removed）与 `work/segment_map.csv`。
- **空文本**：`chars=0` → `text_source=none`、`note=no_text_layer…`，跳到 Step 4/5 交付诚实失败结果（不改用 OCR 编造）。

### Step 2 — 术语表：候选 → 决定 → 锁定
```bash
python3 <skills>/scripts/glossary_tool.py candidates --units /app/work/units.json --out /app/work/glossary_candidates.csv
# 模型据候选 + 领域知识写 /app/work/glossary.csv（可基于 candidates 逐条补 term_zh/status）
python3 <skills>/scripts/glossary_tool.py lock --glossary /app/work/glossary.csv \
  --units /app/work/units.json --out /app/output/glossary.csv --report /app/work/glossary_lock_report.json
```
- 候选来源：全大写缩写、首字母大写短语（≥2 词或 ≥2 次）、高频 2–3 gram（≥3 次）。
- 目标 10–40 条：任务点名的术语必收；高频名词短语、方法名、材料/模型/数据集名、缩写（首次出现“中文全称（英文全称, ABBR）”）。
- `lock` 做规范化与体检：去重合并、补 `first_location`、`variant` 分号分隔、`status∈{locked,pending}`；locked 缺译名、变体含锁定译名、两个 locked 术语共用同一译名 → 记入 `errors/conflicts` 并 `ok=false`，必须先修再继续。
- 拿不准的写 `pending`（restore 会把 pending 术语自动登记进 `uncertainty`）。

### Step 3 — 占位符保护与批量翻译任务单
```bash
python3 <skills>/scripts/protect_fill.py protect --units /app/work/units.json \
  --out /app/work/units_protected.json --map /app/work/protect_map.json
python3 <skills>/scripts/glossary_tool.py audit --glossary /app/output/glossary.csv \
  --units /app/work/units.json --protected /app/work/units_protected.json \
  --out /app/work/prompt_batches.json
```
- 保护规则：文献引用 `[n]`/`(Smith et al., 2020)`/`et al.`、交叉引用 `Fig./Table/Eq./Section N`、数字+单位（`5.3 mm`、`1.2×10^-3 S/cm`）替换为占位符；`equation`/`reference` 原样保留不翻译；`title`/`section` 不掩码；图注/表注保留 `Figure N.`/`表 N` 编号前缀后只掩码正文。
- `audit` 跳过 `equation/reference`，每批 4 个单元（长文可 `--batch-size 5`），每批输出：`context_prev`（上一批末段 80 字符）、`terms_in_batch`、`glossary_all`（`term_en => term_zh [禁用: variant]`）、`masked_src`、5 条硬指令。
- 按 `prompt_batches.json` 逐批翻译，把结果写回 `/app/work/draft.json`：
```json
{"P003": {"tgt": "……⟪N01⟫……", "note": "术语/译法说明"}, "P004": {"tgt": "……"}}
```
- 翻译硬约束：① 占位符原样保留；② locked 术语必须用 `term_zh`，禁用 `variant`；③ 数字/单位/引用/编号不改；④ 不合并、不拆分单元，逐单元一一对应；⑤ 否定（not/no/without/fail to…）与限定（only/at least/up to/exactly…）必须译出；⑥ 指代/歧义照协议第 5 条标注。

### Step 4 — 组装双语对照并补齐契约字段
```bash
python3 <skills>/scripts/protect_fill.py restore --draft /app/work/draft.json \
  --units /app/work/units.json --map /app/work/protect_map.json \
  --glossary /app/output/glossary.csv --out /app/output/bilingual.md \
  --report /app/work/restore_report.json --result /app/output/result.json
```
- 占位符回填原值；缺草稿 → `[!UNTRANSLATED: 草稿缺失]`；草稿漏占位符 → 追加 `[!UNCLEAR: 占位符缺失 …]` 并记入报告；未登记占位符被清除并记 `leftover_placeholders`。
- 自动更新 `stats`（total/translated/flagged/glossary_locked_terms/glossary_pending_terms）、`source_info`（pages/chars/text_source/hf_removed）、`status`（无缺无标 → success，否则 partial；0 单元 → failed + no_text_layer）。
- 自动补齐 `output_contract` 仍为 null 的字段：`*_md/*_file/*_path/bilingual` → 路径；`glossary/terminolog*` → 术语表路径；`*units*/*count*` → 整数计数；`verif*/check*/report*` → verification 字典；`stat*/summary*` → stats；`source*/material*` → source_info；`uncertainty/change*` → 列表；未识别键给结构化对象并注明内容所在文件。

### Step 5 — 机械复核（必做，交付前必跑）
```bash
python3 <skills>/scripts/verify_check.py --result /app/output/result.json \
  --units /app/work/units.json --bilingual /app/output/bilingual.md \
  --glossary /app/output/glossary.csv --case /input/case.json \
  --protected /app/work/units_protected.json --out-dir /app/output --emit-into
```
- 14 项逐项独立复算（见下表），写 `/app/output/verification.md` 与 `/app/output/verify_check.json`；`--emit-into` 把 `validator_verdict`、`self_check`、`gates`、`verification` 四个布尔/计数、`stats.verification_rounds` 写回 result.json。
- 判据只看 `validator_verdict`（PASS/FAIL）；FAIL 时按 `problems` 回到 Step 3/4 修（改 draft 后重跑 Step 4 → Step 5，直至 PASS 或确认只剩必须如实保留的 partial 项）。

### Step 6 — 增益证据（交付前跑一次）
```bash
python3 <skills>/scripts/gain_probe.py --result /app/output/result.json \
  --units /app/work/units.json --bilingual /app/output/bilingual.md \
  --glossary /app/output/glossary.csv --case /input/case.json \
  --protected /app/work/units_protected.json --out-dir /app/output --emit-into
```
- 正常模式（14 项）vs 退化模式（`ablate=all`，仅留 C1/C2）双跑，报告 `delta_checks_executed` 与 `delta_problems_found`；
- 对真实交付包注入 11 类错误反例（漏段/改原文/术语变体/丢数字/占位符残留/未登记 `[!UNCLEAR]`/stats 虚增/契约置 null/产物缺失/术语表冲突/verification 自述造假），要求正常模式全部抓到、退化模式漏检；
- 3 个边界用例：参考文献原样保留含术语名不误杀（PASS）、否定丢失被抓（C10）、否定保留（PASS）。
- 结果写入 `result.gain_evidence` 与 `work/gain_evidence.json`；是「校验层两模式对照」，不是平台白板评测。

## 校验器 14 项（每条都可独立复算）

| 编号 | 检查项 | 复算依据 |
|---|---|---|
| C1 | contract_fields | output_contract 每个字段都存在且非 null |
| C2 | case_id | 存在且与 case.json 一致 |
| C3 | coverage_alignment | 双语段号序列 == units 序列；每个 SRC 归一化后逐字等于原文 |
| C4 | alignment_wellformed | 段号无重复、P/F/T/E/R 各自从 1 连续、SRC/TGT 非空 |
| C5 | terminology_locked | 凡源文含 locked 术语（跳过 reference/equation）→ TGT 必含 `term_zh`，禁用 `variant` 不得出现 |
| C6 | glossary_sane | locked 不自带译名为变体、无空译名、无两个术语共用译名 |
| C7 | placeholders_clean | TGT 无 `⟪..⟫` 残留；已保护原值必须回填进 TGT |
| C8 | numbers_units | SRC 中每个数字（去千分位/全角/Unicode 负号归一）在 TGT 保留 |
| C9 | citations_preserved | SRC 中每个 `[n]`/作者年引用在 TGT 逐字保留 |
| C10 | negation_limits | 源含否定/限定词 → 译文必含对应否定/限定词 |
| C11 | flags_registered | TGT 中 `[!UNCLEAR`/`[!UNTRANSLATED`/`[指代` 所在单元 id 必出现在 uncertainty |
| C12 | stats_consistent | total_units / translated_units / flagged_units / glossary_locked_terms 与复算一致 |
| C13 | status_self_consistent | status 属 {success,partial,failed,blocked}；success 不得有未译；FAIL 不得写 success；verification 布尔/计数与复算一致 |
| C14 | outputs_present | bilingual.md/glossary.csv/verification.md 存在且非空；uncertainty/change_log 为 list，outputs/source_info 为 dict |

gates 六门：`contract(C1/C2/C14)`、`segmentation(C3/C4)`、`terminology(C5/C6)`、`placeholders(C7)`、`fidelity(C8/C9/C10)`、`honesty(C11/C12/C13)`。

## 异常与降级处理

| 症状 | 处理 |
|---|---|
| 扫描件/无文字层（chars=0） | status=failed + status_reason=no_text_layer + uncertainty.no_text_layer；bilingual.md 仅说明头；不 OCR 编造 |
| 某段译文拿不准 | draft 写 `[!UNCLEAR: 原因]`，同时在 result.uncertainty 登记该 unit_id；status 自动 partial |
| 某段来不及译 | 不写入 draft → restore 写 `[!UNTRANSLATED: 草稿缺失]`，status=partial，verify C13 允许 partial |
| 术语冲突（两种写法） | 改 glossary.csv 后重跑 `lock`，至 `ok=true` |
| 草稿漏占位符 | restore 追加 `[!UNCLEAR: 占位符缺失 ⟪N..⟫]` 并记 missing_placeholders，回 Step 3 补 |
| 契约字段名不在映射表 | restore 给结构化对象（含输出文件路径），并在 change_log 说明；C1 仍 PASS |
| 预算将尽 | 用已完成 draft 走完 Step 4–6，result.json 如实 partial |

## 资源与边界

- `resources/terminology-template.csv`：术语表模板；`resources/segment-map-template.csv`：分段映射模板；`resources/checklist.md`：人工复核清单；`resources/result-template.json`：result.json 结构示例（含 validator_verdict/self_check/gates/gain_evidence）。
- `examples/`：`example-case.json`、`example-result.json`（本包实跑产物，含 27 单元/24 译/3 占位符/4 locked 术语/PASS 14 项）、`README.md`（实测数据与复现命令）。
- 纯 Python 3 标准库，无第三方依赖；脚本退出码恒 0，错误写在 JSON 输出（`error` 键）与 stderr traceback。
- 明确边界：不替代专业人工译审；多栏判定针对规则版式（≥6 行、左右各 ≥3）；OCR 不在本包范围（平台有 ocr-tool 时可先 OCR 成文本再交给本包）。
