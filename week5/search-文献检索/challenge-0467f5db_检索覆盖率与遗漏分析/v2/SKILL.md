---
name: recall-coverage-audit
description: Search recall coverage and miss analysis. Freezes a reference set as the denominator, mechanically matches it against retrieved records (DOI/PMID exact, then normalized title, or manual adjudication), computes coverage_rate/miss_rate with per-item hit status, registers every miss with an actionable category attributed to a concrete query_id/field/source, audits supplementary-search marginal gain (blocks no-op re-search), and self-verifies the whole chain. Use when the task asks to measure search coverage / recall against a known reference set, classify missed references, or prove that supplementary queries really reduce misses.
---
# recall-coverage-audit（检索覆盖率与遗漏分析）

给定案例（研究问题 + 冻结参考集 + 查询清单 + 检索记录 + output_contract），完成
**算覆盖 → 列漏检 → 归因到查询式 → 补检边际收益 → 闭环自检** 五件事，交付可独立复算的
`/app/output/result.json`。

## 强制协议（优先级最高）
1. **第 0 步先落骨架并冻结分母**：第一个动作运行 `build_skeleton.py --freeze`。它把
   case 里的参考集归一化进 `result.reference_set.items` 与 `result.items`（逐条判定行），
   并写 `/app/work/coverage_ledger.json`（分母台账）。此后 `result.json` 必须始终存在、可解析。
2. **分母只能来自冻结参考集**：`ref_status=included` 才入分母，`unavailable/retracted` 登记但不入分母。
   **禁止以检索结果自身定义分母**，禁止把没找到的条目从参考集划掉。
3. **机械步骤用脚本，模型只填判断字段**：命中判定/计数/复算/校验全部由脚本做（退出码恒 0，结论看
   `verdict` / `validator_verdict`）。模型只写：漏检归因、每条的 rationale/证据、补检设计、claims。
4. **失败也交付**：任何一步失败仍保留 `result.json`，`status`/`verdict` 如实写，`uncertainties` 记缺口。
5. **预算保护**：平台 64 请求 / 900 秒 / 16384 tokens；脚本运行近乎零成本，模型响应尽量控制在 6–10 次。

## 输入 / 输出
- 输入：`/input/case.json`（真实案例可能用不同 key 名：`reference_set` / `known_set` / 裸
  Crossref（`DOI` 大写、`title` 数组、`issued.date-parts`）/ EuropePMC（`id`+`source=MED`）响应，
  骨架已做归一化与深度探测）、`task.md`。**以实际文件为准，不依据标签假设内容。**
- 工作区：`/app/work`（`coverage_ledger.json`、`records_snapshot.json`、`verify_check.json` 等）。
- 产物：`/app/output/result.json`；整份 result 控制在 100KB 以内（不粘贴全文/大清单）。

## 五步流水线（全部路径以 `/skills/weekly-skill` 安装）

### Step 0 — 骨架 + 分母冻结（必做）
```bash
python3 /skills/weekly-skill/scripts/build_skeleton.py --case /input/case.json \
  --input-root /input --out /app/output/result.json --work-dir /app/work --freeze
```
输出行会打印 `reference=N (included=..) source=.. | queries=.. | records=.. source=..`。
**核对**：若 case 中某条参考文献明显是撤稿/无法获取却被标为 included（或反之），改
`result.reference_set.items[i].ref_status` 与 `result.items[i].ref_status`，并同步把该 ref_id
移入/移出 `work/coverage_ledger.json` 的 `included_ids` / `excluded_ids`。
若打印 `reference=0`，说明未识别到参考集：手工把参考集条目放到
`result.reference_set.items`（含 `ref_id,title,year,identifiers{doi,pmid},inclusion_reason,ref_status`）
并在 `result.items` 建对应行；若 `records=0`，手工把检索记录写到 `work/records_snapshot.json`
的 `{"records":[{record_ref,title,year,identifiers{doi},source_db,query_id}]}`。

### Step 1 — 机械命中判定 + 覆盖率
```bash
python3 /skills/weekly-skill/scripts/coverage_calc.py --result /app/output/result.json \
  --case /input/case.json --snapshot /app/work/records_snapshot.json
```
脚本按「DOI/PMID 归一化精确 → 标题归一化精确」逐条比对，写
`result.items[].hit_status / matched_by / matched_query_id / matched_record_ref` 与 `result.coverage`
（`total_reference,included,unavailable,hit,miss,extra_records,coverage_rate,miss_rate`）。
**规则事前声明**：`coverage.match_rule` 文本已写明口径；若需人工裁决（近似标题/作者+年份），
把该行 `matched_by="manual"` 并写 `rationale` 与 `evidence_quote`，重跑脚本会保留（加 `--keep-manual`）。
机械判定有异议时**不要改 coverage 数字**，改 items 行并重跑脚本复算。

### Step 2 — 模型填写：每条的判定依据 + 漏检归因 + 补检设计
编辑 `/app/output/result.json`（可用 python 小脚本读改写，避免整文件重排）：
1. **hit 条目**：`rationale`（为什么命中、对应哪次查询）、`evidence_quote`（记录标题/摘要逐字片段）、
   `evidence_location`（如 `retrieved_records[3].title`）、`judged=true`。
2. **miss 条目**：`rationale` 写未命中事实，`judged=true`；并在
   `result.miss_registry` 为**每条 miss 恰加一条**：
   ```json
   {"ref_id":"K07","category":"synonym_gap",
    "attribution":{"query_id":"Q1","field":"title/abstract","source_db":"EuropePMC","reason":"具体原因，落到查询词/字段/时间窗/来源"},
    "evidence":"判定依据（标题/年份/查询式与记录的对照事实）",
    "needed_action":"按该类别的补检动作"}
   ```
   `category` 六类：`synonym_gap`（同义表达未覆盖）/ `field_narrow`（字段限制过窄）/ `time_window`（时间窗截断）/
   `source_gap`（来源库未收录）/ `identifier_anomaly`（记录标识异常）/ `other`（须写 reason）。
   别名的旧名（`synonym_not_covered` 等）脚本会规范化，但请直接用上面六类。
   `query_id` **必须**是查询清单里存在的 id；归因必须落到具体 query_id/field/source_db/reason 四元组。
3. **补充检索**：在 `result.supplementary` 写
   ```json
   {"queries":[{"query_id":"Q3","based_on_category":"synonym_gap","query_string":"新查询式（不得与原查询实质相同）",
                "fields":"title/abstract","source_db":"EuropePMC","time_window":"2018-2025",
                "new_hits":["K07"],"rationale":"针对哪类遗漏、为何新增命中"}],
    "effective": true, "stop_rule":"连续两轮新增命中为 0 即停止",
    "residual_misses":[{"ref_id":"K08","explanation":"残余遗漏为何仍在"}]}
   ```
   `new_hits` **只能**填原为 miss 且确实被新查询/新来源命中的参考条目；**没有新增命中就写 `new_hits:[]`、
   `effective:false`**（禁止同义重跑却报遗漏下降）。补检依据来自 case 中实际提供的查询/迭代/新增导入状态；
   case 未提供新检索时如实说明并给 `stop_rule`，不要编造命中。
4. `result.review`：`sampled`（抽检的 ref_id，至少 1–2 条）、`agreement_rate`（0–1）、
   `residual_explanation`（残余遗漏清单解释）。

### Step 3 — 机械审计（漏检 + 补检）
```bash
python3 /skills/weekly-skill/scripts/miss_audit.py --result /app/output/result.json --case /input/case.json
python3 /skills/weekly-skill/scripts/supp_check.py --result /app/output/result.json --case /input/case.json
```
两个脚本回写 `result.miss_registry[].audit` 与 `result.supplementary` 的复算字段
（`new_hits_total / marginal_gain / effective_actual / post_coverage_rate / post_miss_rate`），
并在 stdout 打印 `verdict=PASS|FAIL` 与逐条 FAIL 原因。**FAIL 就按提示改 result 再重跑，直到 PASS。**

### Step 4 — 汇总主张 + 收尾状态 + 校验
在 `result.json` 补：
- `result.summary`（1–2 句：覆盖率、漏检分布、补检前后变化）、`result.verdict` ∈
  `covered_audited | partially_audited | not_audited | cannot_verify`、`result.verdict_basis`、
  `result.run_status`、`status` ∈ `answered | partial | insufficient_evidence | input_error`；
- 顶层 `claims`：每条 `{claim_id,text,kind,source_id,location,evidence:[{paragraph_id,quote}]}`；
  `quote` **必须逐字出现在 result 的标题/evidence/rationale 等文本里**（否则校验判 FAIL）；
- 顶层 `uncertainties`（`summary` + `human_review` 列表）与 `changelog`。
- 若已运行 `gain_probe.py --emit-into` 会写 `result.gain_evidence / result.efficiency`（可选，自测机制对照用）。

```bash
python3 /skills/weekly-skill/scripts/verify_check.py --result /app/output/result.json \
  --case /input/case.json --out /app/work/verify_check.json --ledger /app/work/coverage_ledger.json --emit-into
python3 /skills/weekly-skill/scripts/schema_guard.py --result /app/output/result.json \
  --case /input/case.json --out /app/work/schema_guard.json
```
`verify_check` 做 13 项独立复算（C1–C13）：分母冻结、items 一一对应、覆盖计数与比率复算、漏检登记与归因、
补检防空转、hit 证据、claims 引文回证、复核抽检、契约字段、verdict 一致性；回写顶层
`validator_verdict / self_check / gates / unbacked_numbers`。**`validator_verdict=FAIL` 必须按 problems 修到 PASS。**
可选机制对照（验证校验层能抓污染，不用于交付自检）：
```bash
python3 /skills/weekly-skill/scripts/gain_probe.py --result /app/output/result.json --case /input/case.json \
  --work-dir /app/work --ledger /app/work/coverage_ledger.json --emit-into --inject-pollution
```

## result.json 结构（顶层 6 契约字段 + result 核心键）
```
case_id, status, result{research_question, reference_set{frozen,frozen_at,source,denominator_rule,items[]},
  queries[], items[]{ref_id,ref_status,hit_status,matched_by,matched_query_id,matched_record_ref,
  evidence_quote,evidence_location,rationale,judged}, retrieved_summary{records_seen,source_key},
  coverage{...}, miss_registry[]{ref_id,category,attribution{},evidence,needed_action,audit{}},
  supplementary{queries[],new_hits_total,marginal_gain,effective,effective_actual,post_coverage_rate,
  post_miss_rate,stop_rule,residual_misses[],residual_audit_bad[]}, review{sampled,agreement_rate,residual_explanation},
  steps[], run_status{}, verdict, verdict_basis, gain_evidence{}, efficiency{}},
claims[], uncertainties{}, changelog[]
```

## 校验器会抓的错（verify_check C1–C13）
1. 参考集未冻结 / `items` 与 `reference_set` 不对应 / 分母被改成检索结果自身 / 比率无法复算；
2. 漏检被划掉（miss 未登记）、一漏多登、错登记、category 非法、归因缺 query_id/field/source_db/reason、
   `query_id` 不在查询清单；
3. 补检空转（`effective=true` 但新增命中 0；新查询式与原查询实质相同）、`new_hits` 含非 miss、
   `post_coverage_rate` 复算不符、残余遗漏无解释；
4. hit 缺 rationale/证据定位、claims 引文无法回证、复核抽检缺失、契约字段缺失、verdict 与进度矛盾。

## 异常处置
| 场景 | 处置 |
|---|---|
| 参考集为空/未识别 | 手工建立 `reference_set.items` + `items` 行；`coverage_rate=null`，`verdict=cannot_verify` |
| 标识符缺失 | 退回标题归一化精确匹配；近似匹配用 `matched_by=manual` + rationale + 证据 |
| 检索记录为空 | 全部 included 判 miss 并逐条归因（`source_gap`/`other`），**不补造文献** |
| 记录来源超时/无返回 | 照实登记 `source_gap` + `uncertainties`，不宣称已覆盖该库 |
| 校验 FAIL | 按 problems 改 result 后重跑对应脚本；脚本退出码恒 0，判据看 verdict |

## 已知限制
- 只做给定快照内的覆盖测量/漏检归因/补检复算；不接入实时数据库、不做全文精读、不做正式系统综述纳排。
- 命中判定机械规则仅覆盖标识符精确与标题归一化精确；近似匹配须人工裁决并写明证据。
- `examples/` 为合成示意（虚构标题/DOI），非正式答案；正式结果只能来自平台 3 个固定案例的实际运行。
