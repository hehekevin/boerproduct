# 去除稿件中的冗余防御性表达（discussion-dehedge-v3 / v3）

删去空泛退让，留下必要限定。把论文讨论稿里的「无据疑虑、先立再否、空泛弱化」清理掉，同时保住研究设计边界、阴性结果、数据与比较、引文与后续建议，产出符合任务真实输出契约（output-contract v0.6）的完整修订正文与逐条改动依据。

## 1. 目标用户与验收标准

- 目标用户：投稿前需要让讨论更连贯、专业，又不丢科学边界的科研作者 / 编辑。
- 验收：① 三类多余表达处理到位（删或并句），② 五类必要限定原词保留、有记录支撑，③ 交付 `result.text` 完整正文 + 顶层 `changes[]`（original 逐字出自原稿、revised 逐字出现在修订稿）+ `evidence[]`（`material_id` 对齐材料清单、`supports` 写清支持哪条判断），④ `fidelity_report.json` verdict 非 fail、`contract_check.json` ok=true。
- 明确不做：不按否定词数/删除字数/与范文相似度计分；不改动研究事实；不在无记录处新增数字、引文或结论。

## 2. 依赖与安装

- Python 3.8+ 标准库，零第三方依赖；无需联网。
- 脚本（5 个，均退出码恒 0，结论在输出 JSON 的 verdict 字段）：
  `scripts/build_skeleton.py`、`defensive_scan.py`、`fidelity_check.py`、`contract_guard.py`、`gain_probe.py`。
- 安装：整包复制到工作目录即可；`SKILL.md` 的脚本定位为 `/app/submission/scripts` 优先、校验式 `find` 回退。

## 3. 输入输出

| 项 | 路径 | 说明 |
|---|---|---|
| 输入 | `/input/case.json` | `case_id`、`task`、`materials` 清单（如 `["materials/evidence.md","materials/original.txt"]`） |
| 输入 | `/input/materials/*` | 原稿 `original.txt` 与研究记录 `evidence.md` |
| 中间 | `/app/work/{draft.txt,records.txt,requirements.txt,materials_manifest.json,defensive_report.json}` | Step 0–1 产物 |
| 交付 | `/app/output/result.json` | 契约：`case_id / result.text / evidence[] / changes[] / status{code,reason} / uncertainties[]` |
| 报告 | `/app/work/{fidelity_report.json,contract_check.json,gain_report.json}` | 自检与增益证据 |

## 4. 快速上手（六步，全部 `python3`）

```bash
SK=/app/submission/scripts
python3 "$SK/build_skeleton.py" --case /input/case.json --materials /input/materials --out /app/output --work /app/work
python3 "$SK/defensive_scan.py" --work /app/work --materials /input/materials --case /input/case.json --out /app/work
# 模型按 defensive_report.json 裁定 → 改写 /app/output/result.json
python3 "$SK/fidelity_check.py" --result /app/output/result.json --draft /app/work/draft.txt --records /app/work/records.txt --out /app/work/fidelity_report.json
python3 "$SK/contract_guard.py" --result /app/output/result.json --case /input/case.json --emit-into --out /app/work/contract_check.json
```

## 5. 最小自检清单（逐条实测，全部退出码 0）

在包根目录（`submission/`）执行，产物写临时目录 `SC`：

```bash
SC=/tmp/selfcheck44; mkdir -p "$SC"
python3 scripts/build_skeleton.py --case examples/case.json --materials examples/materials --out "$SC/out" --work "$SC/work"
python3 scripts/defensive_scan.py --work "$SC/work" --materials examples/materials --case examples/case.json --out "$SC/work"
python3 scripts/fidelity_check.py --result examples/example-result.json --draft "$SC/work/draft.txt" --records "$SC/work/records.txt" --out "$SC/work/fid.json"
python3 scripts/contract_guard.py --result examples/example-result.json --case examples/case.json --out "$SC/work/contract.json"
python3 scripts/gain_probe.py --selftest --work "$SC/work" --workdir "$SC/gp" --out "$SC/gain_report.json"
```

实测预期：① `draft_source="original.txt"`、`files=[evidence.md(records),original.txt(draft)]`；② `redundant=3 mixed=0 necessary=5 pairs=1`；③ `verdict=pass 全部 5 项核对通过`；④ `verdict=pass ok=true fixes=0`；⑤ `verdict=pass`、`boundaries 9/9`、`normal_protected_removed=0` vs `blind_protected_removed=2`、`pollution_caught 7/7`。

## 6. 常见问题（FAQ）

- **会误删必要限定吗？** `defensive_scan` 把 N1–N5 单独列出并标 `in_records`；模型只动 `redundant` 整句，`mixed` 只改冗余分句；`fidelity_check` D3 再兜一层，删锚词直接 fail。
- **为什么要 `contract_guard`？** 题面附带的 output-contract v0.6 要求 `status` 是对象、`changes` 在顶层、`evidence` 用 `material_id/supports`、`uncertainties` 是数组；旧写法（status 字符串、changes 在 result 内、`item/source`）会被自动规范化并在 `fixes` 里逐条报告，不会静默吞掉。
- **原稿已经很干净怎么办？** `counts.redundant=0` 且 `pairs=0` 时保持原样、`changes=[]`、`status.code=success`、reason 写明「原稿已合适」，`fidelity_check` 给出「changes 为空…需在 evidence 说明」的提示（非 fail）。
- **材料里没有原稿？** `materials_manifest.json` 记 `status=no_draft_found`，骨架仍写出，`result.text` 留空、`status.code=failed`、`uncertainties` 说明；不拿研究记录冒充正文。
- **为什么不按否定词数删？** 题面明确「不按否定词数、删除字数或与范文相似度计分」；`gain_probe` 的 blind 臂就是按否定词盲删的错解基线（误删 2 句受保护句）。

## 7. 限制

- 规则表是启发式，领域专有的模糊限定（如「该机制可能涉及…」）可能漏判/误判，最终以研究记录与 `fidelity_report.json` 为准人工复核。
- D1/D2 只按数字集合比对，不能证明数字归属正确（把 62.5% 挪到别的指标上抓不到）；D3 只查锚词仍在，不能判断语义被歪曲。
- 改写质量取决于执行模型；脚本只做「定位 + 保真 + 契约」，不做自动改写。
- `examples/` 与 `gain_probe` 冻结样本均为**示意文本，非正式答案**。

## 8. 失败处理

- 任何脚本异常都捕获并继续：`build_skeleton` 缺 case/materials 落 `status=no_draft_found` 骨架；`defensive_scan` 无原稿写 `status=no_draft` 空报告；`fidelity_check` 异常 verdict=fail 并在 warnings 记异常；`contract_guard` 空稿 `ok=false` 不伪造正文；全部 rc=0。
- 模型侧：脚本报错或超时仍要用已有 `result.json` 交付；未完成的核对写进 `uncertainties`。

## 9. 复用

- 同类 writing 题（讨论起草 / 防御性表达预防 / 审稿回复的「过度致歉」清理）可复用 `defensive_scan` 规则表与 `fidelity_check`；只需替换 `REDUNDANT_RULES`/`ANCHOR_RULES` 中对应领域的词表与 `examples/`。
- 契约校验 `contract_guard` 与 `--emit-into` 可单独用于任何 output-contract v0.6 任务。

## 10. 版本与来源

- v3（2026-12）：按真实输入命名与真实输出契约重建。`build_skeleton` 按 `materials` 清单解析角色（只抽原稿，不并记录）；`defensive_scan` 段落感知 + 跨句配对 + `in_records`；新增 `fidelity_check` D1–D5 五道核对；新增 `contract_guard` 自动规范化；`gain_probe` 双臂 + 6 类污染真实子进程 + 9 条边界自测。
- v2（attempt 150422，12-08，66.75）：新增脚本定位/保真/增益，但存在「合并记录进正文」「扫到 evidence.md」「契约旧形状」「脚本定位无校验」等问题。
- v1（attempt 141687，12-04，74.83）：纯模型主笔 + 最小 `clean_check`。
- 规则表吸收公开 defensive_scan 思路并重写；纯标准库自研，无外部代码拷贝。
