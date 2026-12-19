---
name: clean2table-r4
description: 文献数据清洗与标准化 Skill：编号规则库（FM/UC/SN/MM/AF/DD）驱动端到端清洗真实抽取记录，产出可统计数据表+逐格清洗台账+待人工确认清单；改动值沿 row_id+rule_id 回溯原值且逐格内嵌行级 ledger，换算带公式/精度/trace 中间值（可机械复算），无法清洗的脏值逐条登记 uncertainties.dirty_values 不静默丢弃；未知单位/同义冲突/科学冲突只登记不裁决；校验 C1–C14 机械执行、退出码恒 0、失败也交付。触发词：文献数据清洗、数据标准化、clean、normalize、抽取数据去重、单位换算、字段映射、同义归一、changelog、待确认清单。
---

## 强制执行协议（最高优先级，先读本节再执行任何流程）
以下 8 条硬性纪律优先级高于本文档其余内容；与流程步骤冲突时以本节为准。
1. 第0步先落盘骨架：读完 `/input/case.json` 与题面后，第一个写盘动作就是在 `/app/output/result.json` 写骨架（`clean_run.py skeleton` 或手工等价）：case_id 取 case.json；键名按 output_contract 每个字段生成（暂不可填的填 unknown 或空数组，绝不省略键）；status 填 `partial`。此后任意时刻 result.json 必须存在且可解析。
2. 字段一个不缺：最终 result.json 必须含 output_contract 全部键；无法产出时保留键并填 unknown/空数组/说明，原因写入 uncertainties，不得删键、不得编造数据。
3. 广度优先：先让全部产物以最小合格版本存在，再加深高价值部分；禁止在单一产物上耗尽预算。
4. 预算保护：模型请求超 48 次或运行超 700 秒时立即停止新增处理，用现有中间结果完成 result.json 并收尾。
5. 退出码恒 0：所有脚本任何路径（含内容 FAIL、用法错误、输入坏、中断）都退出 0，结论只看 `verdict`/`status`；不要用 `&&` 串联或据 `$?` 判断成败。唯一例外：`check --strict-exit` 可选恢复非零退出。
6. 失败也要交付：中断/失败时仍写 result.json（status 用 `partial`/`input_error`，写明中断位置与已完成部分），绝不缺交付。
7. 最终写盘前自检：JSON 可解析、契约键齐全、case_id 与输入一致、status 如实；再跑 `check --emit-into` 把 C1–C14 的 `verification` 写回 result.json，verdict=fail 时逐条修复后重跑。
8. 增益层降级：`gain_probe.py`（`--selftest` / `--result ... --emit-into`）在剩余预算 ≥40% 时运行并把 `gain_evidence` 写回 result.json；预算不足时写 `"gain_evidence": {"available": false, "reason": "budget_exhausted"}`，不得伪造增益数字。

## 0. 契约速览
- 输入：`/input/case.json`（抽取记录：row_id、来源、字段名/值/单位、条件上下文；组织方加入的格式差异、重复抽取、缺值、未知单位都有明确身份）、task.md、`/input` 下若附单位/数字区域规则文件一并采用。
- 工作区 `/app/work`；产物 `/app/output/result.json`（主）+ `cleaned.csv`/`changelog.jsonl`/`pending_review.json`（辅助，内容已完整嵌入 result）。
- 预算 64 次模型请求 / 900 秒 / 单响应 16384 token。引擎 `/skills/weekly-skill/scripts/clean_run.py`（skeleton|profile|run|check，零第三方依赖，异常全捕获不裸崩）；增益探针 `gain_probe.py`。
- 语义纪律：不同条件/来源上下文不错并（判定键含条件指纹）；字面换算不能替代科学冲突裁决；缺失保持空缺不编造；原值永不删除（`__raw__` 影子 + ledger + changelog 三留痕）；无法清洗的脏值逐条登记 `uncertainties.dirty_values`，绝不静默丢弃。

## 1. 五步主流程（线性执行，不做分支漫游）
### 第1步 抄契约
1. 读 `/input/case.json` 与 task.md 全文（含评分维度表与「本版明确任务范围」）。2. 抄下 output_contract 每个键名（至少 case_id/status/result/claims/uncertainties）。3. 记下 case_id、行数据所在键、行身份字段名、/input 附带规则文件。
### 第2步 落骨架（协议第 1 条的落地，立即执行）
```bash
python3 /skills/weekly-skill/scripts/clean_run.py skeleton --case /input/case.json --outdir /app/output
```
或手工写等价骨架（五字段齐全、status="partial"、契约多出的键填 unknown/空数组）。之后每次写盘覆盖为最新完整状态。
### 第3步 定规则（规则可改：改规则重跑即可）
```bash
python3 /skills/weekly-skill/scripts/clean_run.py profile --case /input/case.json --out /app/work/profile.json
```
以 `resources/rules-template.json` 为模板实例化 `/app/work/rules.json`（实例化样例见 `examples/example-rules.json`），六类规则各司其职：FM 字段映射=字段规范；UC 单位换算=单位转换；SN 同义归一=同义词归一；MM 缺失标记 + AF 异常标记=缺失与异常；DD 重复判定=重复记录；changelog 纪律=来源与变更记录。每条规则含 rule_id/kind/priority/condition/action/rationale/on_fail；priority 小者先执行，冲突先者生效并记录。规则分界：能写成条件+动作的 → 进规则库可改；写不动的（未知单位、同义跨组、科学冲突）→ 一律进 pending_review/human_review，不猜不裁决。
### 第4步 跑清洗（真实执行，禁止只写说明不产生产物）
```bash
python3 /skills/weekly-skill/scripts/clean_run.py run --case /input/case.json --rules /app/work/rules.json --outdir /app/output
```
产出并完整嵌入 result.json 的 result 字段：cleaned_table（含 row_id、`__raw__` 原值影子、行级 `__changes__`/`ledger`）、changelog、pending_review、dedup_report、missing_report、anomalies、conflicts、summary、rules_applied、field_mapping。三重留痕：① 行级台账：被改格 `__raw__[field].ledger = {change_id,kind,original,new,rule_id}`，每行带 `__changes__` 全部变更号，同时 result.changelog 保留全量台账；② 换算中间值：每条 convert 带 trace（factor_source=si_prefix|rule|identity、前后缀因子、net_factor/rule_factor、offset、value_in/value_out、precision、recompute 公式串）；③ 脏值登记：无法清洗的值逐条进 `uncertainties.dirty_values`（row_id/field/value/reason/pending_id），原值保留，与 pending_review 同号。换算/归一/去重纪律：换算保留原值+公式+精度+trace；缺失保持空缺；重复判定键=(归一物质, 归一指标, 条件指纹)——键全同且值相容才合并，指纹不同=重复实验绝不合并，同键异值=科学冲突只登记。脚本不可用时（python 缺失/引擎报错）：按产物结构内联手工执行同一语义（含 trace 与脏值登记），绝不空手收尾。
### 第5步 校验交付（校验点即预先定义的"算对"标准）
```bash
python3 /skills/weekly-skill/scripts/clean_run.py check --result /app/output/result.json --case /input/case.json --emit-into --out /app/work/check.json
python3 /skills/weekly-skill/scripts/gain_probe.py --result /app/output/result.json --case /input/case.json --emit-into --out /app/work/gain.json
```
退出码恒 0，看 `verdict`（pass/fail）；fail 时按 problems 逐条修复后重跑。修复优先用 `run --rules` 调规则重跑（规则可改），不手改 result.json 的产物字段；确需补写只补模型层（claims/uncertainties 文字），再跑 check 复核。交付前自查三问：每个改动值能沿 row_id+rule_id 回到原值吗（ledger 即可核）？换算带公式/精度/可复算 trace 吗？不敢确认的都逐条进 dirty_values/human_review 了吗？

## 2. 输出 schema（result.json，完整模板见 resources/result-template.json）
顶层契约五字段（一个不缺，contract 多出的键按契约补），以下为示意样例（与 `examples/example-result.json` 同型，**非正式案例结果**）：
```json
{"case_id": "取自 case.json", "status": "answered|partial|insufficient_evidence|input_error",
 "result": {"engine": "clean2table-r4/1.0",
  "cleaned_table": {"columns": ["row_id","…"], "rows": [{"row_id": "r1", "substance": "Pb2+",
    "metric": "adsorption_capacity", "value": 0.25, "__units__": {"value": "mg/g"}, "__changes__": ["C0001"],
    "__raw__": {"value": {"source_column": "cap_ug_g", "value_raw": "250 ug/g", "unit_raw": "ug/g", "to_unit": "mg/g",
      "trace": {"factor_source": "si_prefix", "src_prefix_factor": 1e-6, "dst_prefix_factor": 0.001,
                "net_factor": 0.001, "offset": 0, "value_in": 250, "value_out": 0.25, "precision": 4,
                "value_final": 0.25, "recompute": "250 x (1e-06/0.001) +0 = 0.25"},
      "ledger": {"change_id": "C0001", "kind": "convert", "original": "250 ug/g", "new": 0.25, "rule_id": "UC01"}}}}]},
  "changelog": [{"change_id": "C0001", "row_id": "r1", "field": "value", "original": "250 ug/g", "new": 0.25,
                 "rule_id": "UC01", "kind": "convert", "formula": "250 ug/g x 0.001 +0 = 0.25 mg/g",
                 "precision": 4, "trace": {"…": "同 __raw__.trace"}}],
  "pending_review": [{"pending_id": "P0001", "kind": "unknown_unit", "row_id": "r3", "field": "value", "value": "12 xyz", "issue": "…", "suggest": "…"}],
  "field_mapping": {"map": [{"source_column": "cap_ug_g", "target_field": "value", "rule_id": "FM04", "rationale": "…"}], "unmapped_fields": ["…"], "notes": []},
  "rules_applied": [{"rule_id": "UC01", "kind": "unit_convert", "priority": 20, "rationale": "…"}],
  "dedup_report": {"merged_groups": [{"kept_row_id": "r1", "merged_row_ids": ["r2"], "key": ["…"], "rule_id": "DD01"}], "suspected_pairs": []},
  "missing_report": {"fields": {"value": 1}, "cells": [{"row_id": "r6", "field": "value"}]}, "anomalies": [], "conflicts": [],
  "summary": {"rows_in": 6, "rows_out": 5, "changed_cells": 15, "merged_groups": 1, "missing_marked": 1, "unknown_units": 1,
              "dirty_values": 1, "synonyms_normalized": 10, "anomalies": 0, "conflicts": 1, "pending_items": 2},
  "artifacts": {"cleaned_csv": "/app/output/cleaned.csv", "changelog_jsonl": "/app/output/changelog.jsonl", "pending_review_json": "/app/output/pending_review.json"},
  "check_standard": ["…第 3 节 C1–C14…"]},
 "claims": [{"claim_id": "CL001", "text": "…", "kind": "reported|inferred", "source_id": "row_id 或 rule_id",
             "location": "changelog:C0001 | rows:r1 | uncertainties.dirty_values[P0001]", "evidence": [{"paragraph_id": "r1", "quote": "…"}]}],
 "uncertainties": {"unreported": [{"row_id": "r6", "field": "value"}], "unverifiable": ["…"],
                   "conflicts": [{"what": "…", "where": ["r1","r5"], "field": "value", "values": ["0.25","0.41 mg/g"]}],
                   "human_review": ["[P0001] …（r3）"], "dirty_values": [{"row_id": "r3", "field": "value", "value": "12 xyz", "reason": "…", "pending_id": "P0001"}],
                   "summary": "清洗完成：…"}}
```
`check --emit-into` 另写 `verification`（verdict/gates/checks/problems/counts），`gain_probe --emit-into` 另写 `gain_evidence`。

## 3. 机械校验点 C1–C14（`clean_run.py check` 逐项输出，评分器可直接核对）
| id | 校验点 | 不通过的典型后果 |
|---|---|---|
| C1 | output_contract 字段齐全 | 契约缺键，评审无法解析 |
| C2 | case_id 存在且与输入一致 | 结果挂错案例 |
| C3 | status 为约定枚举且如实（空表不得 answered） | 失败被写成成功 |
| C4 | summary 计数与正文一致（changed_cells/rows_out/merged/pending/dirty==unknown_units） | 计数造假或漏登记 |
| C5 | changelog 7 字段齐全、change_id 唯一、kind 合法 | 台账不可回溯 |
| C6 | convert 必带 formula 与 precision | 换算无公式/无精度 |
| C7 | 换算 trace 可逐步复算（标量 value_final==new；区间 ends 双端复算） | 中间值被改坏无法发现 |
| C8 | 每行 `__changes__` 条数==该行 changelog 条数且 ledger.change_id 在内 | 行级台账与全量台账脱节 |
| C9 | uncertainties 六键齐全且 summary 非空 | 未报告/不确定项缺失 |
| C10 | 每个 pending_id 在 human_review 可定位 | 待确认项无人接管 |
| C11 | 脏值逐条登记：dirty_values 条数==summary.dirty_values==unknown_units，且 pending 脏值同号 | 脏值被静默丢弃 |
| C12 | claims 六字段齐全、kind ∈ reported/inferred、evidence 为数组 | 结论不可核验 |
| C13 | claims 的 source_id 指向已有 row/rule/change，location 指针可解析，evidence 非空 | 结论悬空无依据 |
| C14 | ledger{kind,original,new,rule_id}==对应 changelog 条目，被改格未丢原值影子 | 原值被覆盖、改回不去 |
可消融闸门（`--ablate all` 关闭）：`trace_recompute`=C7、`dirty_registration`=C10/C11、`claims_backtrace`=C13、`ledger_consistency`=C8/C14；其余为 `contract_complete` 闸门。

## 4. 异常处置表（遇到即执行，不另行请示）
| 异常 | 识别 | 处置 |
|------|------|------|
| 单位无法识别 | 解析失败/基准或分母不同/未被 UC 规则处理 | 原值保留，进 pending_review(kind=unknown_unit) 并逐条登记 dirty_values，不猜换算 |
| 同义冲突 | 同一成员映射到多个归一名 | 双向登记 synonym_conflict，不归一，进 human_review |
| 缺失/越界 | 缺失记号/空值；AF 规则命中 | 缺失→空缺不编造（missing_report）；越界→原值保留只标记（anomalies） |
| 编码错乱/坏 JSON | 多编码尝试仍不可解析 | status=input_error，落含契约键的骨架与原因说明，退出 0 |
| 空表 | rows=0 | status=insufficient_evidence，summary 写明未发现行数据，骨架仍交付 |
| 重复记录 vs 重复实验 | 判定键含条件指纹 | 键全同且值相容→合并并记 kept/merged；指纹不同→绝不合并，登记 suspected_pairs 与 dirty_values |
| 科学冲突 | 同键异值/同指标异源差异超容差 | 只登记 conflicts+human_review，不裁决 |
| 运行中断 | 任意异常 | 仍写 result.json（status 如实+中断位置），退出 0，绝不缺交付 |

## 5. 最小调用示例（示意，非正式答案）
输入（`examples/example-case.json` 节选，合成数据）：`{"case_id":"demo-001","records":[{"row_id":"r1","source":"PaperA","adsorbate":"Pb(II)","field_name":"q_e","cap_ug_g":"250 ug/g","condition":"25C pH7"}, …共 6 行]}`
```bash
python3 /skills/weekly-skill/scripts/clean_run.py skeleton --case /input/case.json --outdir /app/output
python3 /skills/weekly-skill/scripts/clean_run.py profile  --case /input/case.json --out /app/work/profile.json
# 据 profile 实例化 /app/work/rules.json（参照 resources/rules-template.json 与 examples/example-rules.json）
python3 /skills/weekly-skill/scripts/clean_run.py run      --case /input/case.json --rules /app/work/rules.json --outdir /app/output
python3 /skills/weekly-skill/scripts/clean_run.py check    --result /app/output/result.json --case /input/case.json --emit-into --out /app/work/check.json
python3 /skills/weekly-skill/scripts/gain_probe.py --result /app/output/result.json --case /input/case.json --emit-into --out /app/work/gain.json
```
示意输出（`examples/example-result.json` 实跑）：rows_in 6 / rows_out 5（r2 合并入 r1）/ changed_cells 15 / conflicts 1（r5 vs r1 不裁决）/ dirty 1（r3 "12 xyz"）/ missing 1（r6 "ND"）；`check` verdict=pass（C1–C14 全过）。

## 6. 已知限制与维护
- 科学冲突只登记不裁决——裁决需领域判断，一律进 uncertainties.conflicts + human_review。
- 温标等仿射换算须规则显式给 factor+offset；跨维度换算（质量↔摩尔）不猜；ppm↔mg/L 须规则显式声明近似系数并在 rationale/claims 标注"近似"。
- 编码错乱/列名全缺失/行嵌套过深时降级为原样保留+全量待确认，不强行清洗；dirty_values 是登记不是豁免，原值留在表中，统计时由使用者决定排除。
- 换一批表/换列名：只改 `/app/work/rules.json` 的 condition 与字段字典即可重跑，无需改代码；重复运行结果一致（规则按 (priority,rule_id) 稳定排序，无随机性）。
- 维护：规则增删改只动 rules.json；单位换算与 trace 字段说明见 `resources/units-table.md`；校验点清单见 `resources/checklist.md`；版本号在 result.engine 与 `verification.validator`。
