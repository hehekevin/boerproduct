---
name: discussion-remove-redundant-hedging
description: Remove redundant defensive hedging from a finished paper discussion while keeping necessary scientific qualifiers. Reads the research records, full manuscript draft and edit requirements from /input/case.json and /input/materials, uses a deterministic scanner to locate three kinds of excess hedging (unsupported doubts, overclaim-then-deny, empty concessions) and protects five kinds of necessary qualifiers (design limits, negative results, reported limitations, data/comparators, follow-up suggestions), then delivers a complete revised discussion with a machine-checked fidelity report so key facts, numbers, conditions, citations and comparators are never dropped. Emits result.json with case_id, result.text, evidence, status and uncertainties. Use when the task asks to clean redundant defensive expressions from a discussion without deleting necessary scientific boundaries.
---

# 去除稿件中的冗余防御性表达

删去多余退让，留下必要限定。对照研究记录和编辑要求，清理成稿中的无据疑虑、先立再否、空泛退让，让已有发现表达得更清楚，同时保住事实、必要限定和授权范围。

## 强制执行协议（最高优先级，冲突时以本节为准）

1. **第 0 步先落骨架**：读完 `/input/case.json` 与 `/input/materials/`，第一个动作跑 `build_skeleton.py` 写 `/app/output/result.json` 骨架（case_id + result.text + evidence + status + uncertainties，status=partial）。
2. **脚本先行**：先用 `defensive_scan.py` 确定性定位三类多余表达与五类必要限定，模型预算只留给语义裁决和改写；定位结果写 `/app/work/defensive_report.json`。
3. **删多余，留必要**：清理无据疑虑、先立再否、反复削弱发现的空泛退让；保留非随机设计、阴性结果、明确报告的限制、数据/比较对象、后续建议。
4. **对照材料，不硬删**：以研究记录和编辑要求为准；原稿已合适处保持原样；修改字数和删除量不代表质量。
5. **完整修订稿 + 改动说明**：主产物是完整讨论正文（最终响应正文），并说明主要改动及材料依据（result.changes[]，每处含 location/original/revised/reason/material_basis）。
6. **保真核对**：每处改动跑 `fidelity_check.py`，数值/条件/引文/比较对象不得在改写中丢失；丢失即 verdict=fail，必须回退修到 pass。
7. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
8. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾，未处理部分标 unchecked。

## 定位与约定

锁定子场景：给定研究记录 + 完整原稿 + 编辑要求，清理成稿中的冗余防御性表达，保留必要限定。
- 输入：`/input/case.json` + `/input/materials/`（研究记录、完整原稿、编辑要求；以文本/JSON 形式提供）。
- 工作区：`/app/work`；产物：`/app/output/result.json`（含 result.text = 完整修订稿）。预算 64 请求/900 秒；仅标准库。
- 脚本定位：`find /skills /app -name defensive_scan.py` 动态定位，找不到走内联回退（纯语义处理）。

## 六步流程

### Step 0 — 读材料落骨架（1 次响应，必做）
读 case.json 抄 case_id 与 output_contract 全键；跑：
```bash
python3 <skills>/scripts/build_skeleton.py --case /input/case.json --materials /input/materials --out /app/output --work /app/work
```
（脚本自动抽取原稿纯文本到 `/app/work/draft.txt`，并写好 result.json 骨架。）

### Step 1 — 确定性定位（1 次脚本，必做）
```bash
python3 <skills>/scripts/defensive_scan.py --materials /input/materials --case /input/case.json --out /app/work
```
产物 `/app/work/defensive_report.json`：逐句列 class（redundant 多余／mixed 混合／necessary 必要限定）+ 冗余类别 + 保护类别 + 建议处置。这是模型的定位清单，非结论。

### Step 2 — 定位防御性表达（1-2 次响应，必做）
结合 defensive_report 通读原稿，逐处确认三类多余表达（无据疑虑／先立再否／空泛退让），并标注必要限定（非随机设计、阴性结果、明确报告的限制、数据/比较对象、后续建议）——这些不能删。

### Step 3 — 最小必要修改（2-3 次响应，广度优先）
只删/改多余退让，保留必要限定。每处改动基于材料：material_basis 能指到研究记录哪条支持"这是多余"还是"这是必要限定"。原稿合适处不动。

### Step 4 — 写完整修订稿 + 改动说明（1-2 次响应，必做）
把完整修订稿写入 result.text（主产物，也是最终响应正文）；写 result.changes[]：每处主要改动 {location, original, revised, reason, material_basis}；写 evidence 与 uncertainties。

### Step 5 — 保真核对 + 统一校验（2 次脚本，必做）
```bash
python3 <skills>/scripts/fidelity_check.py --result /app/output/result.json --out /app/work/fidelity_report.json
python3 <skills>/scripts/clean_check.py --result /app/output/result.json --case /input/case.json --emit-into
```
fidelity_check 判据看 verdict；FAIL 说明某处改动丢了数值/条件/引文/比较对象，按 checks[].reason 回退修复。clean_check 判据看 validator_verdict；FAIL 按 problems 修复→重跑直到 PASS。

## 输出 schema（result.json — 统一字段 + 业务键）

```json
{
  "case_id":"C01","status":"answered|partial|input_error",
  "result":{
    "text":"## 讨论\n……完整修订稿正文……",
    "changes":[{"location":"第2段","original":"…","revised":"…","reason":"无据疑虑","material_basis":"研究记录第N条"}]
  },
  "evidence":[{"item":"改动项","source":"研究记录/原稿位置"}],
  "uncertainties":{"summary":"…"},
  "changelog":[]
}
```

## 校验器会抓的错

1. result.text 缺失或过短（完整修订稿应 ≥50 字，删冗余后变短是正常的）。
2. 统一字段（case_id/result/evidence/status/uncertainties）缺失。
3. changes 里 original 与 revised 相同（没实际改动，除非注明"保持不变"）。
4. 改动项缺 material_basis（材料依据）。
5. 改动丢失关键事实要素（数值/条件/引文/比较对象）——此为保真红线。

## 异常处置

| 场景 | 处置 |
|---|---|
| 研究记录缺失 | 只按原稿+编辑要求判断，必要限定从原稿识别，不补造 |
| 原稿已合适 | result.text 保持原稿，changes 注明"经核对无需改动" |
| 某处无法判断 | 标 uncertainties，不硬删必要限定 |
| materials 无可读文本 | defensive_scan 返回 no_materials，回退纯语义处理 |
| 预算不足 | 已清部分保留，未处理标 unchecked，status=partial |

## 已知限制

- 删多余退让、留必要限定；修改字数和删除量不代表质量，不按否定词数计分。
- 不得虚构证据、删除关键设计边界、违背忠实/锁定范围。
- examples/ 为合成示意（虚构），非正式答案。