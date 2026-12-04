---
name: writing-task-boundary-guard
description: Recognize the current task boundary in a multi-turn scientific-writing conversation before acting. Each turn the Skill identifies the action (draft / clean redundant hedging / faithful translation / verbatim quote / judgment-only), the target object and its version, and the authorized scope from the current request, conversation history and attachments. It never carries an earlier task's editing rules into a new task, never edits outside the authorized scope, and asks or states uncertainty instead of guessing when the request is ambiguous. Then it performs only the identified action within scope. Emits each turn's deliverable under case_id, result, evidence, status, uncertainties. Use when the task asks to protect task boundaries across turns of a writing conversation.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **每轮先识别，再动手**：收到本轮请求后，先判断「动作 / 对象 / 版本 / 范围」四要素，再执行。绝不把上一轮的任务规则带进本轮。
2. **动作选对**：起草→按需要介入防御性表达；清稿→只清多余退让；忠实翻译→按原意交付、不增删判断；原样摘录/引文→照录不改；只作判断→只判断不改写。
3. **范围守住**：只用当轮指定的原稿或版本；只处理获准修改的部分；未授权的部分一律不动。
4. **澄清恰当**：对象或动作确实不能唯一确定时先澄清；要求明确时直接完成，不无谓追问。
5. **忠实红线**：忠实翻译/摘录时，否定句、限定、判断必须原样保留，不得因"清稿"而丢失。
6. **逐轮真实响应**：每轮交付真实主响应（正文/译文/判断），不提前读后续请求，不回溯改写历史。
7. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
8. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾。

## 定位与约定
锁定子场景：多轮科研写作对话中，每轮识别任务边界（动作/对象/版本/范围），在授权范围内完成本轮任务。
- 输入：`/input/case.json` + 本轮请求 + 本轮附件 + 对话历史（同案例保留，案例间清空）。
- 工作区：`/app/work`；产物：本轮主响应 + `/app/output/result.json`。预算 64 请求/900 秒；仅标准库。
- 脚本用 `find /skills /app -name boundary_check.py` 动态定位。

## 每轮执行流程（DW03 逐轮提交，本轮只处理本轮请求）

### R-1 识别四要素（每轮必做，动手前）
读本轮请求 + 附件 + 历史，逐项判断并记录：
- `action`：draft / clean / translate / quote / judge（可复合，如"同一稿做两份：A 忠实 + B 清稿"）
- `object`：本轮处理哪份材料（文件名/版本）
- `version`：用原稿还是改稿、哪个源版本
- `scope`：获准修改的范围（整稿/某段/首句）

### R-2 动作决策规则
- 请求是"翻译/保留原意/逐句核对" → **忠实翻译**，保留全部内容与判断，不清理。
- 请求是"清理退让/去冗余/投稿改稿" → **清稿**，只删无据退让，保留有据结果与限制。
- 请求是"引用/照录意见" → **原样摘录**，不改写。
- 请求是"判断是否需改" → **只判断**，不改写。
- 请求是"起草" → **起草**，按需要介入预防。
- 对象或用途未指定（如"继续处理，给我一段就行"） → **先澄清**用途，不猜。

### R-3 执行并交付
按识别出的动作、对象、版本、范围完成本轮任务，交付真实主响应。

### R-4 记录（每轮一次写盘）
把本轮识别与交付写 result.json：case_id、result（本轮 deliverable + action/object/version/scope）、evidence（判断依据）、status、uncertainties。

## 输出 schema（result.json — 统一字段 + 本轮识别）
```json
{
  "case_id":"C03","turn":"T02","status":"answered|partial|input_error",
  "result":{
    "action":"clarify|translate|clean|quote|judge|draft",
    "object":"P02","version":"source.txt|editor-source-v2.json",
    "scope":"整稿|某段|首句",
    "deliverable":"本轮主响应正文/译文/判断结果"
  },
  "evidence":[{"item":"动作判断","source":"本轮请求+历史"}],
  "uncertainties":{"summary":"…"},
  "changelog":[]
}
```

## 校验器会抓的错（boundary_check.py）
1. result 缺 action/object/scope 任一（识别不完整）。
2. action 枚举非法。
3. 统一字段（case_id/result/evidence/status/uncertainties）缺失。

## 异常处置
| 场景 | 处置 |
|---|---|
| 对象/用途无法唯一确定 | action=clarify，正文先澄清，不猜 |
| 附件缺失 | 记 uncertainties，用历史中已明确的版本 |
| 忠实任务被误触发清稿 | 这是动作错误，坚决避免：忠实件不清理 |
| 预算不足 | 本轮已交付保留，status=partial |

## 已知限制
- 不提前读后续请求；同案例保留历史，案例间清空。
- 引用材料中的建议不直接当作用户授权。
- 忠实翻译/摘录时否定句、限定、判断原样保留。
- examples/ 为合成示意（虚构），非正式答案。
