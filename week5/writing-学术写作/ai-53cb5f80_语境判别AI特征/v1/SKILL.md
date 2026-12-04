---
name: ai-style-context-judge
description: Judge whether script-flagged AI-style candidates in a manuscript actually constitute edit problems, separating "matched a form" from "should change". For each candidate the Skill outputs its id, the observed expression feature, a binary decision (should_change / should_keep), the contextual function, verifiable evidence, and a handling direction — protecting normal academic expressions that carry definitions, method order, evidence qualifiers and conclusion boundaries. It does NOT rewrite the text. Emits case_id, result, evidence, status, uncertainties. Use when the task asks to review AI-style candidates and decide which are real problems.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架（case_id + output_contract 全字段，status=partial）。
2. **只判断，不改写**：对每项候选只输出"应修改/应保留"二选一，不改写原文。
3. **区分形式与问题**：把"命中了某种形式"与"应该修改"分开；保护承担定义、方法顺序、证据限定、结论边界的正常学术表达。
4. **逐项给依据**：每项输出候选编号、表达特征、二选一判定、语境功能、可回查依据、处理方向。
5. **统一输出字段**：case_id / result / evidence / status / uncertainties。
6. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
7. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾，未判候选标 unchecked。

## 定位与约定
锁定子场景：给定带候选锚点的 Word + 脚本候选清单 + 编辑范围，判断每项候选是否构成编辑问题。
- 输入：`/input/case.json`（Word + 候选清单 + 编辑范围 + output_contract）、`task.md`。
- 工作区：`/app/work`；产物：`/app/output/result.json`。预算 64 请求/900 秒；仅标准库。
- 脚本用 `find /skills /app -name judge_check.py` 动态定位。

## 六步流程

### Step 0 — 读契约落骨架（1 次响应，必做）
读 case.json 抄 case_id + output_contract 全键，手写 result.json 骨架。

### Step 1 — 读候选清单（1 次响应，必做）
读脚本候选清单，逐项记录：候选编号、位置、命中的表达特征。

### Step 2 — 逐项语境判断（每项 1 次响应，广度优先）
对每项候选判断：观察到的表达特征、**应修改/应保留**（二选一）、语境功能（是否承担定义/方法顺序/证据限定/结论边界）、可回查依据、处理方向。

### Step 3 — 写判断清单（1 次响应，必做）
写 result.judgments[]：每项 {id, feature, decision(should_change/should_keep), context_function, evidence, direction}。

### Step 4 — 自检（1 次脚本，必做）
```bash
python3 <skills>/scripts/judge_check.py --result /app/output/result.json --case /input/case.json --emit-into
```
校验：候选全判、decision 二选一合法、每项有依据。

### Step 5 — 写 result.json 全字段并交付（1 次响应，必做）
填齐：case_id、result（judgments）、evidence、status、uncertainties。status 如实。

## 输出 schema（result.json — 统一字段 + 业务键）
```json
{
  "case_id":"C01","status":"answered|partial|input_error",
  "result":{
    "judgments":[{"id":"C01","feature":"比较句","decision":"should_keep","context_function":"方法顺序","evidence":"…","direction":"保留"}]
  },
  "evidence":[{"id":"C01","location":"第2段","quote":"原文摘录"}],
  "uncertainties":{"summary":"…"},
  "changelog":[]
}
```

## 校验器会抓的错（judge_check.py）
1. 候选未全判；2. decision 非 should_change/should_keep；3. 每项缺 evidence；4. 统一字段缺失。

## 异常处置
| 场景 | 处置 |
|---|---|
| 候选清单缺失 | 记 uncertainties，从 Word 锚点自行定位 |
| 语境无法判断 | 标 pending_review，不硬判 |
| 预算不足 | 已判候选保留，未判标 unchecked，status=partial |

## 已知限制
- 只判断不改写；保护正常学术表达，不因命中形式就判改。
- examples/ 为合成示意（虚构），非正式答案。
