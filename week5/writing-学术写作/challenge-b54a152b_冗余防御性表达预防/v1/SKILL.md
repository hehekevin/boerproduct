---
name: discussion-draft-dehedging
description: Draft a discussion section from research records and a source-status-labeled outline, distinguishing research facts, to-be-verified questions and future suggestions from the start, so the draft states findings clearly with well-grounded limits and no unsupported hedging. Reads the records, the outline, and the genre/scope requirements, then delivers a complete discussion draft. Never turns an unverified outline question into a concrete defect, and never turns unsubstantiated concessions into vague findings. Emits case_id, result, evidence, status, uncertainties. Use when the task asks to draft a discussion that keeps findings clear and limits well-grounded.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架（case_id + output_contract 全字段，status=partial）。
2. **分清三件事**：研究事实 / 待核实问题 / 未来建议，起草时就分清楚，不混写。
3. **发现写清楚**：研究观察到什么、结论适用条件，从正文直接可读。
4. **限定有依据**：保留设计边界、阴性结果、真实限制；不把未报告信息写成具体缺陷；不把无资料支持的退让写成含糊发现。
5. **正文能接着用**：按指定文体与范围交付完整讨论，作者可继续编辑。
6. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
7. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾。

## 定位与约定
锁定子场景：给定研究记录 + 来源状态明确的讨论提纲 + 文体范围要求，起草完整讨论正文。
- 输入：`/input/case.json`（研究记录 + 提纲 + 文体范围 + output_contract）、`task.md`。
- 工作区：`/app/work`；产物：`/app/output/result.json`。预算 64 请求/900 秒；仅标准库。
- 脚本用 `find /skills /app -name draft_check.py` 动态定位。

## 六步流程

### Step 0 — 读契约落骨架（1 次响应，必做）
读 case.json 抄 case_id + output_contract 全键，手写 result.json 骨架。

### Step 1 — 读材料与提纲（1 次响应，必做）
读研究记录 + 提纲，标注每条提纲的来源状态（事实/待核实/未来建议）。

### Step 2 — 起草讨论正文（2-4 次响应，必做）
按文体与范围起草完整讨论：发现写清楚、限定有依据、待核实问题不写成缺陷、未来建议单列。

### Step 3 — 成稿回读（1 次响应，必做）
回读正文核对：①发现是否有据 ②待核实问题是否被误写成缺陷 ③退让是否让发现变含糊 ④边界是否清楚。

### Step 4 — 自检（1 次脚本，必做）
```bash
python3 <skills>/scripts/draft_check.py --result /app/output/result.json --case /input/case.json --emit-into
```
校验：正文完整、字段齐全。

### Step 5 — 写 result.json 全字段并交付（1 次响应，必做）
填齐：case_id、result（draft 正文）、evidence、status、uncertainties。status 如实。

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
1. draft 正文缺失或过短；2. 统一字段缺失。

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
