# recall-coverage-audit — 检索覆盖率与遗漏分析 Skill（v2）

针对 Bohrium 产品赛「科研检索」赛道「检索覆盖率与遗漏分析」(challenge-0467f5db) 的参赛 Skill。
锁定子场景：**冻结参考集做分母 + 机械命中判定与覆盖率计算 + 漏检分类登记归因到查询式 + 补检边际收益校验（防空转）+ 闭环自检**。

## 1. 用途与适用条件

给定研究问题、检索查询/检索记录与已知关键文献集合（参考集，可含撤稿/不可用条目），完成五件事：

1. **参考集冻结**：`build_skeleton.py --freeze` 自动把参考集归一化进 `result.reference_set.items`
   与逐条判定行 `result.items`，标注 `included/unavailable/retracted`，并写分母台账
   `/app/work/coverage_ledger.json`；覆盖率分母 = `included` 条目，**绝不以检索结果定义分母**。
2. **覆盖测量**：`coverage_calc.py` 按「标识符（DOI/PMID 归一化）精确 → 标题归一化精确」
   逐条机械比对，写 `items[].hit_status` 与 `coverage`（含 `extra_records`：检索结果里与参考集
   无关的记录数——检索数量多 ≠ 覆盖好）；机械结果有异议可改判 `matched_by=manual` + 证据。
3. **漏检分类登记**：每条 miss 恰一条 `miss_registry` 登记，`category` 六类
   （`synonym_gap / field_narrow / time_window / source_gap / identifier_anomaly / other`），
   `attribution` 落到具体 `query_id/field/source_db/reason` 且 `query_id` 必须存在于查询清单；
   "把没找到当不相关"和"归因泛泛"都会被 `miss_audit.py` 与 `verify_check.py` 判 FAIL。
4. **补充检索校验（防空转）**：`supp_check.py` 机械复算 `new_hits_total / marginal_gain /
   post_coverage_rate / post_miss_rate`；`effective=true` 但新增命中为 0 = 补检空转判 FAIL；
   补检查询式与原查询实质相同判空转预警；残余遗漏逐条解释；`stop_rule` 必填。
5. **闭环自检与增益对照**：`verify_check.py` 做 13 项独立复算（C1–C13）并回写
   `validator_verdict / self_check / gates / unbacked_numbers`；`schema_guard.py` 守结构；
   `gain_probe.py` 以正常 vs 退化（ablate）双跑 + 污染反例实测校验层增益，写 `result.gain_evidence`。

**不适用**：不做数据库实时接入、不全文精读、不做系统综述正式纳排流程；缺什么登记什么，不脑补。

## 2. 目标用户与典型场景

| 角色 | 场景 | 得到什么 |
|------|------|---------|
| 科研人员 / 系统综述检索者 | 检索了几轮，需要知道已知关键文献漏了几篇、漏在哪次查询 | 冻结分母的覆盖率 + 逐条漏检归因到查询式/字段/来源 |
| 研究助理 / 图书馆员 | 为课题组维护检索策略，要证明补充检索真的有用 | 补检边际收益台账（new_hits / marginal_gain / post_rate）+ 停止规则 |
| 复核者 | 抽查覆盖率口径与漏检归因是否成立 | 可独立复算的 coverage + `miss_registry[].audit` + 污染反例自测 |
| 教学 / 培训 | 演示"分母冻结 + 机械匹配 + 归因纪律"的检索审计方法 | 可复算的对照实验（`gain_evidence`） |

## 3. 依赖与环境

| 项 | 要求 |
|----|------|
| Python | **3.8+**（本包在 3.13 上实测通过），只用标准库 |
| 第三方依赖 | **零** |
| 操作系统 | Linux / macOS / Windows（路径全部 argparse 参数化，无硬编码路径） |
| 资源上限 | 平台契约：≤50 个 UTF-8 文本文件、单文件 ≤500 KB、总计 ≤2 MB、脚本 ≤8 个（本包 7 个） |

## 4. 安装与运行

**安装**：把 `submission/` 挂到评测约定路径 `/skills/weekly-skill`，无安装步骤、无依赖、无需联网。

```bash
# Step 0（必做，第一个动作）：落骨架 + 归一化参考集/查询/检索记录 + 冻结分母 + 写台账
python3 /skills/weekly-skill/scripts/build_skeleton.py --case /input/case.json \
  --input-root /input --out /app/output/result.json --work-dir /app/work --freeze

# Step 1：机械命中判定 + 覆盖率（读 work/records_snapshot.json）
python3 /skills/weekly-skill/scripts/coverage_calc.py --result /app/output/result.json \
  --case /input/case.json --snapshot /app/work/records_snapshot.json

# Step 2（模型）：逐条填 hit 证据/rationale、每条 miss 的 miss_registry 归因、supplementary 补检、review 抽检

# Step 3：机械审计（漏检登记/归因 + 补检边际收益）
python3 /skills/weekly-skill/scripts/miss_audit.py --result /app/output/result.json --case /input/case.json
python3 /skills/weekly-skill/scripts/supp_check.py --result /app/output/result.json --case /input/case.json

# Step 4：汇总 claims/verdict/uncertainties 后双重自检
python3 /skills/weekly-skill/scripts/verify_check.py --result /app/output/result.json \
  --case /input/case.json --out /app/work/verify_check.json --ledger /app/work/coverage_ledger.json --emit-into
python3 /skills/weekly-skill/scripts/schema_guard.py --result /app/output/result.json \
  --case /input/case.json --out /app/work/schema_guard.json

# 可选：增益对照 + 污染反例自测（回写 result.gain_evidence / efficiency）
python3 /skills/weekly-skill/scripts/gain_probe.py --result /app/output/result.json \
  --case /input/case.json --work-dir /app/work --ledger /app/work/coverage_ledger.json \
  --emit-into --inject-pollution
```

所有脚本：**退出码恒 0**（结论在输出 JSON 的 `verdict/validator_verdict` 与 stdout 的 PASS/FAIL），
运行失败不中断交付；`--dry-run` 只打印不写盘（coverage_calc / miss_audit / supp_check 支持）。

## 5. 输入与输出

- **输入**：`/input/case.json`（研究问题 + 参考集 + 查询/检索记录 + `output_contract`）、`task.md`。
  提取对 key 命名不敏感：支持 `reference_set.items` 等命名，也支持裸 Crossref（`DOI` 大写、
  `title` 数组、`issued.date-parts`）与 EuropePMC（`id` + `source=MED`）记录形态。
- **输出**：`/app/output/result.json`
  - 顶层：`case_id` / `status` / `result` / `claims` / `uncertainties` / `changelog`（+ `output_contract` 全部字段）
    + `validator_verdict` / `self_check` / `gates` / `unbacked_numbers`
  - `result` 内：`research_question`、`reference_set`（冻结分母 `frozen/frozen_at/source/denominator_rule/items[]`）、
    `queries[]`、`items[]`（逐条命中判定）、`retrieved_summary`、`coverage`、
    `miss_registry[]`（遗漏归因）、`supplementary`（补检边际收益）、`review`、`steps`、
    `run_status`、`verdict`、`verdict_basis`、`gain_evidence`、`efficiency`
  - 判定体系：`ref_status`（included/unavailable/retracted，决定是否入分母）× `hit_status`（hit/miss）
    × `matched_by`（identifier/title/manual）；miss 必有 `miss_registry` 归因，hit 必有证据与 claims 回证。
  - `verdict`：`covered_audited` | `partially_audited` | `not_audited` | `cannot_verify`；
    `status`：`answered` | `partial` | `insufficient_evidence` | `input_error`。
- **工作区产物**：`/app/work/coverage_ledger.json`（分母冻结台账）、`records_snapshot.json`（归一化记录）、
  `skill_marker.json`、`verify_check.json`、`schema_guard.json`、`gain_evidence.json`、
  `gain_probe_polluted.json`（污染反例副本，仅自测）。

## 6. 最小调用示例（示意，非正式案例答案）

`examples/example-case.json`（合成，标题/DOI 虚构）与 `examples/example-result.json`
（由本包脚本链实际跑出，已标注 `_note` 为示意）：

- 参考集 6 条（K05 撤稿不入分母 → included=5）→ 初始命中 K01/K02/K03（`coverage_rate=0.6`），
  漏检 K04（`synonym_gap`，归因 Q1 未覆盖 app/smartphone 同义词）与 K06（`time_window`，2017 早于窗口起点）；
- 补检 Q3 新增命中 K04 → `post_coverage_rate=0.8` / `post_miss_rate=0.2`；K06 登记为残余遗漏并解释。

示意输出关键片段：

```json
{
  "case_id": "demo-covgap-001", "status": "answered",
  "result": {
    "reference_set": {"frozen": true, "frozen_at": "2026-11-19", "source": "reference_set.items"},
    "coverage": {"denominator_basis": "frozen_reference_set", "total_reference": 6,
                  "included": 5, "unavailable": 1, "hit": 3, "miss": 2,
                  "extra_records": 1, "coverage_rate": 0.6, "miss_rate": 0.4},
    "miss_registry": [{"ref_id": "K04", "category": "synonym_gap",
      "attribution": {"query_id": "Q1", "field": "title/abstract", "source_db": "EuropePMC", "reason": "..."},
      "evidence": "...", "needed_action": "..."}],
    "supplementary": {"new_hits_total": 1, "marginal_gain": 1, "effective": true,
      "post_coverage_rate": 0.8, "post_miss_rate": 0.2},
    "verdict": "covered_audited"
  },
  "validator_verdict": "PASS", "gates": {"coverage": true, "miss_audit": true, "supplementary": true,
    "evidence": true, "contract": true}
}
```

## 7. 自测与验收

**v2 样本自测（2026-12-19，Windows / Python 3.13，`examples/example-case.json`）**

| # | 步骤 | 结果 |
|---|------|------|
| S1 | `build_skeleton.py --freeze` | reference=6 (included=5, 1 retracted) source=reference_set.items；queries=2；records=4；台账 included_ids=5 |
| S2 | `coverage_calc.py` | HIT K01/K02/K03 (identifier)、MISS K04/K06、extra_records=1、coverage_rate=0.6 / miss_rate=0.4 |
| S3 | `miss_audit.py` | verdict=PASS；K04/K06 category_valid / attribution_complete / query_id_exists 全 True |
| S4 | `supp_check.py` | verdict=PASS；Q3 新增去重命中 1 条 ['K04']；effective_actual=True；post 0.8 / 0.2 |
| S5 | `verify_check.py` | validator_verdict=PASS；13 项检查全部 applied+OK；gates 全 true |
| S6 | `schema_guard.py` | PASS: 结构完整 |
| S7 | `gain_probe.py --inject-pollution` | normal steps=32 / degraded steps=10（delta=22）；污染反例 normal mode 判 FAIL 并抓出 7 条问题、degraded mode PASS → 校验层有效 |
| S8 | 污染样本 | 篡改 coverage_rate=1.0 / 清空漏检登记 / 补检空转 / 清空证据链 → `verify_check`/`gain_probe` 正常模式判 FAIL |

**验收要点（A1–A10）**

- A1 覆盖率分母来自冻结参考集（台账可核对），不是检索结果条数；
- A2 `coverage_rate=hit/included` 可被任意第三方用 result 内的计数复算；
- A3 每条 miss 恰一条登记且 `category` 合法、`attribution` 四元组完整、`query_id` 真实存在；
- A4 hit 条目有 `matched_by` + 记录定位 + 逐字 `evidence_quote` + `rationale`；
- A5 补检 `new_hits` ⊆ miss、`effective` 与实际新增一致、`post_coverage_rate` 复算一致；
- A6 残余遗漏逐条有 `explanation`，`stop_rule` 写明停止条件；
- A7 claims 的 `quote` 逐字出现在 result 文本中（`unbacked_numbers` 为空）；
- A8 `output_contract` 全部字段在顶层存在；`verdict/status` 与测量进度一致；
- A9 参考集含撤稿/不可用条目时不入分母但被登记（K05 样例）；
- A10 污染样本被正常模式抓出而退化模式放过（S7/S8），证明校验层不是空转。

## 8. 限制与边界

1. 增益对照（`gain_probe`）对象是**本校验层**正常 vs 退化模式，**不等于**平台基础 Agent 对照；平台白板对照由平台生成。
2. 干净示例输入上四类漏检 delta 为 0（无违规可漏，符合预期）；增益证据主要来自污染反例副本。
3. 机械匹配只覆盖标识符精确与标题归一化精确；近似匹配须人工裁决（`matched_by=manual` + 证据）。
4. `examples/` 全部为合成案例（虚构标题/DOI），非正式答案；正式结果只能来自平台 3 个固定案例的实际运行。
5. 本 Skill 不做实时检索/数据库接入；补检只能基于 case 中实际提供的查询与记录，不得编造命中。
6. 追问轮次（`clarification_rounds`）按每轮 3 条折算的估计量，非实测交互次数。
