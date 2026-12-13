---
name: discussion-draft-dehedging-prevent
description: Draft a paper discussion from research records and a source-status-labeled outline while preventing redundant defensive hedging from the start. Reads the records, the outline and the genre/scope requirements, uses a deterministic triage engine to label each outline item as fact / to-verify / future (so unverified hypotheses are never written as study defects and grounded findings are never blurred by vague caveats), drafts a complete editable discussion, then machine-checks the draft against an empty-cliche blacklist and an unreported-defect guard so no ungrounded hedge slips in. Emits result.json with case_id, result.draft, evidence, status and uncertainties. Use when the task asks to draft a discussion that keeps findings clear and limits well-grounded.
---

# 讨论起草中的冗余防御性表达预防

把研究发现写清楚，从讨论初稿开始——起草时就分清研究事实、待核实问题和未来建议，写出主张有据、边界清楚的讨论正文。

## 强制执行协议（最高优先级，冲突时以本节为准）

1. **第 0 步先落骨架**：读完 `/input/case.json` 与 `/input/materials/`，第一个动作跑 `build_skeleton.py` 写 `/app/output/result.json` 骨架（case_id + result.draft + evidence + status + uncertainties，status=partial）。
2. **脚本先行**：先跑 `outline_triage.py` 把提纲逐条贴来源状态（fact/to_verify/future），模型预算只留给语义裁决与起草；结果写 `/app/work/triage_report.json`。
3. **分清三件事**：研究事实 / 待核实问题 / 未来建议，起草时就分清楚，不混写。
4. **发现写清楚**：研究观察到什么、结论适用什么条件，从正文直接可读。
5. **限定有依据**：保留设计边界、阴性结果、真实限制；不把未报告信息写成具体缺陷；不把无资料支持的退让写成含糊发现。
6. **空转黑名单护起草**：起草后跑 `draft_check.py`，出现空转套话（"具有重要意义/值得深入探索/前景广阔"）或无据缺陷（"材料未报告的…缺陷"）判 FAIL，回退修到 pass。
7. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
8. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾。

## 定位与约定

锁定子场景：给定研究记录 + 来源状态明确的讨论提纲 + 文体范围要求，起草完整讨论正文（预防冗余防御性表达，而非事后删改）。
- 输入：`/input/case.json`（研究记录 + 提纲 + 文体范围 + output_contract）、`/input/materials/`。
- 工作区：`/app/work`；产物：`/app/output/result.json`（含 result.draft = 完整讨论正文）。预算 64 请求/900 秒；仅标准库。
- Skill 挂载在 `/skills/weekly-skill`，脚本在 `/skills/weekly-skill/scripts/`。脚本定位用校验式命中：先检查 `/skills/weekly-skill/scripts/outline_triage.py` 存在则采用该目录；否则用 `find /skills -name outline_triage.py` 取第一个；再找不到走内联回退（本文档已含全部规则，可直接语义处理）。

## 五步流程

### Step 0 — 读契约落骨架（1 次响应 + 1 次脚本，必做）
读 case.json 抄 case_id 与 output_contract 全键，跑：
```bash
python3 <skills>/scripts/build_skeleton.py --case /input/case.json --materials /input/materials --out /app/output --work /app/work
```

### Step 1 — 提纲来源识别（1 次脚本，必做）
```bash
python3 <skills>/scripts/outline_triage.py --materials /input/materials --out /app/work
```
产物 `/app/work/triage_report.json`：逐条提纲标 `source_status` ∈ fact（研究已报告的事实/结果/方法边界）/ to_verify（待核实问题/假设）/ future（未来建议）/ unknown。这是起草对齐清单，非结论。

### Step 2 — 起草讨论正文（2-4 次响应，必做）
按文体与范围起草完整讨论。对齐规则：
- fact → 写成明确发现/限定（可直接"观察到/结果表明/较对照显著"）。
- to_verify → 写为"尚待核实/有待进一步确认"，**绝不写成已证实的缺陷或发现**。
- future → 单列"今后可开展…"，不写成已发生事实。
- 空转套话（"具有重要意义/值得深入探索/前景广阔"）不入稿；必要限定（设计边界/阴性结果/报告限制）写具体。

### Step 3 — 成稿回读 + 机器核对（1 次响应 + 3 次脚本，必做）
回读正文核对：①发现是否有据 ②待核实问题是否被误写成缺陷 ③退让是否让发现变含糊 ④边界是否清楚。跑：
```bash
python3 <skills>/scripts/fidelity_check.py --result /app/output/result.json --materials /input/materials --case /input/case.json --out /app/work
python3 <skills>/scripts/defensive_scan.py --result /app/output/result.json --out /app/work
python3 <skills>/scripts/draft_check.py --result /app/output/result.json --case /input/case.json --emit-into
```
判据：fidelity_check 看 unverified/dropped 数值（非 0 则回查是否虚构/丢写关键结果）；defensive_scan 看冗余命中（起草正文仍残留多余退让则改）；draft_check 看 validator_verdict，FAIL 按 problems 修复→重跑直到 PASS。

### Step 4 — 写 result.json 全字段并交付（1 次响应，必做）
填齐：case_id、result.draft（正文）、evidence（发现来源）、status、uncertainties。status 如实。

## 输出 schema（result.json — 统一字段 + 业务键）

```json
{
  "case_id":"C01","status":"answered|partial|input_error",
  "result":{"draft":"## 讨论\n……完整正文……"},
  "evidence":[{"item":"发现X","source":"研究记录第N条"}],
  "uncertainties":{"summary":"…"},
  "changelog":[]
}
```

## 校验器会抓的错（draft_check.py）

1. result.draft 缺失或过短（完整讨论正文应 ≥100 字）。
2. 统一字段（case_id/result/evidence/status/uncertainties）缺失。
3. 空转套话（"具有重要意义/值得深入探索/前景广阔"等）。
4. 无据缺陷表述（"材料未报告的…缺陷/局限"）——应转 uncertainties。

## 异常处置

| 场景 | 处置 |
|---|---|
| 提纲来源状态缺失 | 按"待核实"处理，不臆断为事实 |
| 研究记录不足 | 边界如实写"未报告"，不补造 |
| 预算不足 | 已写部分保留，status=partial |

## 已知限制

- 只起草讨论正文，不附来源表/自评表。
- 不把未报告信息写成具体缺陷。
- examples/ 为合成示意（虚构），非正式答案。