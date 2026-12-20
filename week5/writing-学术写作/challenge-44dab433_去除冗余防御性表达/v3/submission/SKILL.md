---
name: discussion-dehedge-v3
description: 去除论文讨论稿中的冗余防御性表达——只删「无据疑虑、绝对化自否、空泛弱化」，保留研究设计边界、阴性结果、数据与比较、引文与后续建议；产出符合 output-contract v0.6 的完整修订正文 + 逐条改动 + 材料依据，并附五道忠实度机器核对。
---

# 去除稿件中的冗余防御性表达（v3）

## 任务与输出契约（以 case.json 的 task 与实际 output-contract 为准）
- 输入：`/input/case.json`（`task`、`materials` 清单）+ `/input/materials/`（原稿 `original.txt`、研究记录 `evidence.md` 等）。
- 交付：`/app/output/result.json`，形状必须是：
```json
{"case_id":"C01","result":{"text":"完整修订正文"},
 "evidence":[{"material_id":"材料编号","supports":"对应主张"}],
 "changes":[{"location":"第3段","original":"原稿逐字原句","revised":"改后逐字原句或空串","reason":"删/改理由","material_basis":"materials/evidence.md"}],
 "status":{"code":"success","reason":""},"uncertainties":[]}
```
- `status.code ∈ success|partial|unable_to_determine|refused|failed`；`changes` 在顶层；`evidence` 用 `material_id` + `supports`；不得伪造文件、引用或执行状态。`result.text` 必须是**完整正文**，改动清单不能替代正文。

## 评判口径（必须先记住）
- 删得对不对，看**研究记录**是否支持该限定，不看否定词数量、不看删了多少字、不求与范文相似。
- 润色目标：论证连贯、语言专业、适合期刊投稿——在保留核心发现、关键比较、必要研究边界的前提下修改。
- 准确稿可保持原样；必要科学限定、阴性结果、忠实翻译、授权外保留文本**不**算多余设防。

## 删留判定表
| 类别 | 特征 | 处理 |
|---|---|---|
| 无据疑虑 | 记录里没有的混杂/未知因素、「读者应持保留态度」「尚存争议」 | 删原句 |
| 先立再否 | 前句绝对化（所有/一切/必然/普遍适用），后句又否认或反悔 | 合并成有边界的单一结论，保留记录里的限制 |
| 空泛弱化 | 「可能或许影响结果」「在一定程度上」「似乎/看起来」「仍需谨慎解读」而无具体对象 | 删或并句 |
| 必要边界 | 非随机/单中心/回顾性/样本量 n=…、随访短、外推需谨慎 | **保留原词**，可顺势润色 |
| 阳性/阴性结果 | 62.5% 高于 43.8%、P=0.021、两组无显著差异 | 保留数字与比较对象；阴性结果不得删 |
| 引文/建议 | [1]、(2024)、今后应开展多中心 RCT | 保留 |

## 六步流程（命令以 python3；输出都在 `/app/work`）
```bash
SK=/app/submission/scripts
[ -f "$SK/defensive_scan.py" ] || SK=$(dirname "$(find /skills /app -maxdepth 6 -type f -name defensive_scan.py 2>/dev/null | head -1)")
# Step 0 抽原稿/记录，落真实契约骨架（result.text 只放原稿，不并入 evidence）
python3 "$SK/build_skeleton.py" --case /input/case.json --materials /input/materials --out /app/output --work /app/work
# Step 1 只扫原稿，段落感知分句，给每句分类（redundant / mixed / necessary / neutral）+ 先立再否配对
python3 "$SK/defensive_scan.py" --work /app/work --materials /input/materials --case /input/case.json --out /app/work
```
- **Step 2 裁定**：读 `defensive_report.json` 的 `findings`、`necessary`、`pairs`。`necessary` 一字不动（可润色衔接）。`redundant` 删整句。`mixed` 只改冗余部分、同句必要限定保留。`pairs` 的上一句绝对化结论按记录改为有边界表述。原稿已干净（`counts.redundant=0` 且 `pairs=0`）则保持原样，在 `status.reason` 写明并让 `changes=[]`。
- **Step 3 最小必要修改**：只做三类动作——删除（`revised:""`）、并句、把绝对化表述改为记录支持的有边界表述；不做与冗余/连贯无关的重写，不引入原稿与记录之外的新数字、新引文、新结论。术语与数字逐一照抄原稿。
- **Step 4 写 `/app/output/result.json`**：`result.text` 为完整修订稿（逐段改写，段落标题保留）；`changes` 每条 `original` 必须逐字出自原稿、`revised` 必须逐字出现在修订稿（删除类留空串）；`evidence` 每条 `material_id` 用 case.json `materials` 清单原文写法，`supports` 写清支持了哪条保留/删除判断（如保留「随访时间较短」是因为记录「随访时间较短，无法排除失访偏倚」）。
- **Step 5 双校验**（两条都跑，看 verdict，不靠退出码）：
```bash
python3 "$SK/fidelity_check.py" --result /app/output/result.json --draft /app/work/draft.txt --records /app/work/records.txt --out /app/work/fidelity_report.json
python3 "$SK/contract_guard.py" --result /app/output/result.json --case /input/case.json --emit-into --out /app/work/contract_check.json
```
- **Step 6 按报告修稿**：`fidelity_report.json` 任一 check `passed:false` 就回到 Step 3 改正文；`contract_check.json` 出现 `problems` 就修 `result.json`；`warnings`（如 changes 为空、evidence 缺 supports）逐条处理。不改退出码、不伪造报告。

## 五道忠实度核对（fidelity_check 3.0，先看这几项）
| 核对 | 判定 | 违反意味着 |
|---|---|---|
| D1 原稿数字不消失 | 原稿每个数字须在修订稿中 | 删了数据 |
| D2 不出现原稿/记录外数字 | 新数字=fail | 虚构证据 |
| D3 受保护锚词不消失 | 设计边界/阴性结果/限制/比较/建议/引文原词须保留 | 删了必要边界 |
| D4 changes 可回证 | original⊂原稿、非删除类 revised⊂修订稿 | 改动清单写错位置 |
| D5 长度比 | 修订/原稿 ∈ [0.55,1.6] 否则 review | 删过头或扩写过头 |

## 校验器会抓的错（实测反例，全部 fail）
- 删数值（D1）：把「缓解率 62.5%，高于对照组 43.8%」改成「缓解率高于对照组」→ fail。
- 删设计边界/引文/比较对象/阴性结果（D3）：删「单中心回顾性队列」「[1]」「高于对照组」「无显著差异」→ fail。
- 虚构数字（D2）：新增「提高 23.4%」→ fail。
- 改动清单与正文不一致（D4）：original 不在原稿或 revised 不在修订稿 → fail。
- 契约旧形状（contract_guard 自动规范化并报告）：status 用字符串 `answered`、changes 放在 result 内、evidence 用 `item/source`、uncertainties 用对象 → 会被改成契约形状，`fixes` 记录每处改动。

## 异常处置（任何异常都照常产出 result.json 且退出码为 0）
| 情况 | 处置 |
|---|---|
| case.json 缺失/坏 JSON | `build_skeleton` 照常落骨架（case_id="unknown"）；按 materials 清单外推 |
| materials 无原稿（只有记录） | `materials_manifest.json` 的 `status=no_draft_found`；在 `result.text` 留空并 `status.code=failed`、`uncertainties` 写明「未找到原稿」，不得拿记录冒充正文 |
| 原稿文件名不同（draft/manuscript/含「稿」） | `build_skeleton` 按角色识别，`materials_manifest.json` 记 `draft_source`，以 `work/draft.txt` 为准 |
| 原稿已适合直接投稿 | `changes=[]`、`status.code=success`、reason 说明「原稿已合适」；evidence 仍需写核心理由 |
| 某脚本报错 | 读 stderr，继续用已有 `result.json` 完成交付；在 `uncertainties` 记录未完成的核对 |

## 已知限制
- 规则表是启发式：对领域专有的模糊限定（如「该机制可能涉及…」）可能漏判或误判，最终以研究记录与 `fidelity_report.json` 为准人工复核。
- D2 只按数字集合比对，不能证明数字归属（如把 62.5% 挪到别的指标上）。
- D3 只查锚词是否仍在，不能判断语义是否被歪曲；`fidelity` 的 D5 长度比只是提示。
- 本研究不预置任何正式答案；`examples/` 与 `gain_probe` 内置文本均为**示意样例**，非真实稿件或评分答案。
