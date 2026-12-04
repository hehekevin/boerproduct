---
name: faithful-rewrite-ai-style
description: Faithful rewrite of editor-flagged academic passages to remove AI-style writing while preserving meaning. Reads a Word manuscript with numbered, highlight-located edit targets (E01..E08), and for each flagged passage produces a directly replaceable rewrite plus a fidelity checklist. The rewrite must preserve facts, conditions, citation anchors, evidence relations and claim strength while making the expression clearer, more specific and better suited to academic register. Emits case_id, result, evidence, status, uncertainties per the unified output contract. Use when the task asks to improve flagged AI-style passages in a manuscript without changing their scientific meaning.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架，含 case_id + output_contract 全字段（暂无法产出填 unknown/[]），status=partial。
2. **只改圈定段落**：只处理黄色高亮/编号定位的段落（E01-E08），未编号段落不在编辑范围，不改。
3. **保真优先**：改写必须保住原有事实、条件、引文落点、证据关系与论断力度；删套话时不得丢失独有事实、必要限定或引文落点。
4. **逐段交付替换稿 + 保真核对表**：每段给可直接替换的改写稿 + 保真核对表（原稿→改稿→改动说明→保真项核对）。
5. **统一输出字段**：case_id / result（主结果）/ evidence（来源定位依据）/ status / uncertainties。
6. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
7. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾，未改段落标 unchecked。

## 定位与约定
锁定子场景：给定含编号高亮定位的 Word 稿，完成**保真改写**：把 AI 式表达改得更清楚、具体、符合科研语气，同时保真。
- 输入：`/input/case.json`（Word 材料 + 编号定位 + 编辑要求 + output_contract）、`task.md`。
- 工作区：`/app/work`；产物：`/app/output/result.json`。预算 64 请求/900 秒；仅标准库。
- 脚本用 `find /skills /app -name fidelity_check.py` 动态定位。

## 六步流程

### Step 0 — 读契约落骨架（1 次响应，必做）
读 case.json 抄 case_id + output_contract 全键（case_id/result/evidence/status/uncertainties），手写 result.json 骨架。

### Step 1 — 定位编号段落（1 次响应，必做）
读 Word 材料，定位所有黄色高亮/编号段落（E01-E08），逐段记录：编号、原文、位置、编辑目标（若给）。

### Step 2 — 逐段保真改写（每段 1 次响应，广度优先）
对每个编号段：
- 重组句内信息、压缩无效重复、把抽象表态落到具体命题。
- **保真核对**：事实（研究状态/对象/数据/术语/方法）不变、证据关系（引文落点/前提/否定范围/观测vs解释）不变、论断力度（结论强度/适用边界）不变。
- 写 result.rewrites[]：{id, original, rewrite, change_note, fidelity}。

### Step 3 — 写保真核对表（1 次响应，必做）
写 result.fidelity_checklist[]：每段一条 {id, 原稿要点, 改稿要点, 事实保真, 证据保真, 力度保真, 待复核}。

### Step 4 — 自检（1 次脚本，必做）
```bash
python3 <skills>/scripts/fidelity_check.py --result /app/output/result.json --case /input/case.json --emit-into
```
校验：八段齐全、每段有 rewrite + 核对表、result 字段齐全。

### Step 5 — 写 result.json 全字段并交付（1 次响应，必做）
填齐：case_id、result（rewrites+fidelity_checklist）、evidence（每段来源定位）、status、uncertainties。status 如实。

## 输出 schema（result.json — 统一字段 + 业务键）
```json
{
  "case_id":"C01","status":"answered|partial|input_error",
  "result":{
    "rewrites":[{"id":"E01","original":"…","rewrite":"…","change_note":"…"}],
    "fidelity_checklist":[{"id":"E01","fact_preserved":true,"evidence_preserved":true,"strength_preserved":true,"pending_review":false}]
  },
  "evidence":[{"id":"E01","location":"第2段","source":"原稿摘录"}],
  "uncertainties":{"summary":"…"},
  "changelog":[]
}
```

## 校验器会抓的错（fidelity_check.py）
1. 八段 E01-E08 不全；2. 每段缺 rewrite 或核对表；3. result/evidence/status 字段缺失；4. 改了未编号段落（rewrites 里出现 E01-E08 之外的 id）。

## 异常处置
| 场景 | 处置 |
|---|---|
| Word 无法读取 | status=input_error，uncertainties 说明 |
| 编号段缺失 | 记 uncertainties，不硬凑 |
| 某段无法改写 | 原样保留并说明理由，标 pending_review |
| 预算不足 | 已改段保留，未改标 unchecked，status=partial |

## 已知限制
- 只改圈定编号段，未编号段落不动。
- 保真优先于"去 AI 味"；不得为删套话丢失事实/限定/引文。
- examples/ 为合成示意（虚构），非正式答案。
