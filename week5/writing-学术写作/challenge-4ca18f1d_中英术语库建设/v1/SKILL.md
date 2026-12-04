---
name: bilingual-termbase-builder
description: Accumulate, verify and maintain a bilingual (Chinese-English) terminology library for a declared scientific domain. Reads the case's domain brief and source materials, collects candidate terms, checks each term's Chinese and English usage and concept correspondence against the evidence, merges duplicate word forms only with justification, and outputs terms.json, pending.json, sources.json, evidence.json, changes.json, run-log.json and summary.md. Every collected term carries a stable id, zh/en expressions, sub-domain, definition, usage boundary, aliases, evidence ids and status; unverifiable terms go to the pending table with a reason. Uses only the provided offline materials; never pads to hit a quantity target. Use when the task asks to build or maintain a bilingual terminology library with traceable evidence.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作建 `/app/output/` 下七个文件骨架（terms.json / pending.json / sources.json / evidence.json / changes.json / run-log.json / summary.md），并写 result.json。
2. **每条必带证据**：收录术语必须有稳定 ID、中英文、子方向、简要定义、使用边界、别名、证据 ID、收录状态。证据要指到文献标识 + 真实原文短引文 + 具体位置 + 实际阅读范围。
3. **不编造不凑数**：不得为达到数量目标编造术语；无法确认进待补证表并说明原因。
4. **状态如实四值**：材料未提供记 missing、已有未读记 unread、访问失败记 access_failed、概念确实不对应才记 concept_mismatch。
5. **合并需理由**：重复词形只有核对概念一致后才合并，changes.json 记录合并去向与修改前后值；关键词出现≠确立定义。
6. **失败也交付**：任何中断仍写 result.json 与七个文件。脚本退出码恒 0，判据看 verdict。
7. **预算保护**：模型请求超 40 次或 700 秒即停止，交付当前结果和未完成说明。

## 定位与约定
锁定子场景：在申报领域内积累、核验、维护中英术语库，产出可逐条回查的结构化成果。
- 输入：`/input/case.json` + materials/（领域 brief、来源卡 sources.json、旧表、变更请求等）。只允许离线材料，不联网。
- 工作区：`/app/work`；产物：`/app/output/`（七个文件 + result.json）。预算 64 请求/900 秒；仅标准库。
- 脚本用 `find /skills /app -name term_check.py` 动态定位。

## 六步流程

### Step 0 — 读契约建骨架（1 次响应，必做）
读 case.json 抄 case_id；建七个文件骨架 + result.json。区分三案例：C01 审核旧表 / C02 从文献建新表 / C03 维护旧表。

### Step 1 — 整理候选（1-2 次响应，必做）
从来源材料整理候选术语：中英文、子方向、候选定义。归并重复词形（概念一致才并）。

### Step 2 — 读证据核对概念（2-4 次响应，广度优先）
逐条读证据（来源卡/文献短引文/位置），核对：原文用法、中英概念是否对应、定义是否成立。状态如实记 missing/unread/access_failed/concept_mismatch/ok。

### Step 3 — 输出正式表 + 待补证表（1-2 次响应，必做）
- terms.json：确认条目（collected），每条含全字段 + 证据 ID + 收录状态。
- pending.json：无法确认条目 + 原因。
- evidence.json / sources.json：逐条证据与来源。

### Step 4 — 检查关联 + 记录（1 次脚本，必做）
```bash
python3 <skills>/scripts/term_check.py --out-dir /app/output --out /app/work/term_check.json --emit-into
```
校验：每条字段齐全、证据关联、状态合法。FAIL 按 problems 修复→重跑。

### Step 5 — 写 run-log 与 summary（1 次响应，必做）
写 run-log.json（执行条件、原始输出、修改记录、未完成部分）+ summary.md（范围、成果、待补证、限制）。写 result.json 全字段。

## 输出 schema（七个文件 + result.json）
```json
// terms.json
{"terms":[{"id":"T01","zh":"比表面积","en":"specific surface area","sub_domain":"吸附表征","definition":"…","usage_boundary":"…","aliases":["SSA"],"evidence_ids":["E01"],"status":"collected"}]}
// pending.json
{"pending":[{"id":"P01","zh":"…","en":"…","reason":"证据不足：原文未给出明确定义"}]}
// evidence.json
{"evidence":[{"id":"E01","source_id":"S01","quote":"…","locator":"第3页第2段","read_scope":"摘要+方法","term_ids":["T01"]}]}
// sources.json / changes.json / run-log.json / summary.md（结构见 README）
```

## 校验器会抓的错（term_check.py）
1. terms.json 无条目；2. 每条缺 zh/en/definition/usage_boundary/status；3. 状态枚举非法；4. 证据 ID 不在 evidence.json；5. 已收录但无证据；6. pending 缺原因。

## 异常处置
| 场景 | 处置 |
|---|---|
| 证据不足 | 进 pending 并说明原因，不编造 |
| 访问失败/未读 | 如实记 access_failed/unread，不冒充已核 |
| 概念不对应 | 记 concept_mismatch，不强行收录 |
| 预算不足 | 交付当前结果 + 未完成说明，status=partial |

## 已知限制
- 只允许离线材料，不联网；离线建表不声称已完成联网检索。
- 不编造术语凑数量；关键词出现≠确立定义。
- examples/ 为合成示意（虚构），非正式答案。
