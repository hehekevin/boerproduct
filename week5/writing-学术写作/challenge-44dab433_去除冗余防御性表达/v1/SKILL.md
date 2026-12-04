---
name: discussion-dehedge-clean
description: Remove redundant defensive hedging from a finished paper discussion while keeping necessary qualifiers. Reads the research records, the full manuscript draft and the edit requirements, then delivers a complete revised discussion that strips unfounded doubts, first-overclaim-then-deny claims and empty concessions, while preserving facts, data, comparison targets, negative results, reported restrictions and the author's follow-up suggestions. Keeps the draft unchanged where it already fits the records, and explains each main change with its material basis. Emits the revised discussion as the main response text and a result.json with result.text plus evidence, status and uncertainties. Use when the task asks to clean redundant defensive expressions from a discussion without deleting necessary scientific boundaries.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 与 `/input/materials/` 后，第一个动作写 `/app/output/result.json` 骨架（case_id + result.text + evidence + status + uncertainties），status=partial。
2. **删多余，留必要**：清理无据疑虑、先设立再否认的强主张、反复削弱发现的空泛退让；保留数据、比较对象、阴性结果、真实限制、作者后续建议、非随机设计边界。
3. **对照材料，不硬删**：以研究记录和编辑要求为准；原稿已合适处保持原样；修改字数和删除量不代表质量。
4. **完整修订稿 + 改动说明**：主产物是完整讨论正文（最终响应正文），并说明主要改动及材料依据。
5. **保真红线**：不得虚构关键证据、不得删除关键设计边界、不得违背忠实/锁定范围（违反即重大错误）。
6. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
7. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾，未处理部分标 unchecked。

## 定位与约定
锁定子场景：给定研究记录 + 完整原稿 + 编辑要求，清理成稿中的冗余防御性表达，保留必要限定。
- 输入：`/input/case.json` + `/input/materials/`（研究记录、完整原稿、编辑要求）。
- 工作区：`/app/work`；产物：`/app/output/result.json`（含 result.text = 完整修订稿）。预算 64 请求/900 秒；仅标准库。
- 脚本用 `find /skills /app -name clean_check.py` 动态定位，找不到走内联回退。

## 六步流程

### Step 0 — 读材料落骨架（1 次响应，必做）
读 case.json 抄 case_id 与 output_contract 全键；读 materials/ 下研究记录、完整原稿、编辑要求。手写 result.json 骨架（result.text 暂填原稿或空）。

### Step 1 — 定位防御性表达（1-2 次响应，必做）
通读原稿，逐处定位三类多余表达：
- 无据疑虑：材料未报告的干扰因素、对结果的空泛存疑。
- 先设立再否认：先把结论夸大到"所有情况"，再郑重否认。
- 空泛退让：反复用"可能/或许/有待"削弱已有有据发现。
同时标注**必要限定**（非随机设计、阴性结果、明确报告的限制），这些不能删。

### Step 2 — 最小必要修改（2-3 次响应，广度优先）
只删/改多余退让，保留必要限定。每处改动基于材料：能指到研究记录哪条支持"这是多余"还是"这是必要限定"。原稿合适处不动。

### Step 3 — 写完整修订稿（1 次响应，必做）
把完整修订稿写入 result.text（这是主产物），同时作为最终响应的正文交付。

### Step 4 — 写改动说明与证据（1 次响应，必做）
写 result.changes[]：每处主要改动 {location, original, revised, reason, material_basis}。写 evidence 与 uncertainties。

### Step 5 — 自检与交付（1 次脚本，必做）
```bash
python3 <skills>/scripts/clean_check.py --result /app/output/result.json --case /input/case.json --emit-into
```
判据看 validator_verdict；FAIL 按 problems 修复→重跑直到 PASS。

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

## 校验器会抓的错（clean_check.py）
1. result.text 缺失或过短（完整修订稿应 ≥50 字，删冗余后变短是正常的）。
2. 统一字段（case_id/result/evidence/status/uncertainties）缺失。
3. changes 里 original 与 revised 相同（说明没实际改动，除非原稿合适需注明"保持不变"）。

## 异常处置
| 场景 | 处置 |
|---|---|
| 研究记录缺失 | 只按原稿+编辑要求判断，必要限定从原稿识别，不补造 |
| 原稿已合适 | result.text 保持原稿，changes 注明"经核对无需改动" |
| 某处无法判断 | 标 uncertainties，不硬删必要限定 |
| 预算不足 | 已清部分保留，未处理标 unchecked，status=partial |

## 已知限制
- 删多余退让、留必要限定；修改字数和删除量不代表质量，不按否定词数计分。
- 不得虚构证据、删除关键设计边界、违背忠实/锁定范围。
- examples/ 为合成示意（虚构），非正式答案。
