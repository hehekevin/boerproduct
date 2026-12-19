# SUBMISSION — recall-coverage-audit v2（challenge-0467f5db 检索覆盖率与遗漏分析）

## 好任务

科研检索最常见的错觉是"检索结果很多"等于"关键文献都找到了"。本题要求围绕一个已知参考集，
把**覆盖率算对（分子分母可核对）、漏检说清（每条落到具体查询式/字段/来源）、补检做实（遗漏真的下降）**
这三件事做成可被 Agent 调用的 Skill。它值得做，是因为四种失效极普遍且都"看起来像对的"：
以结果定义分母（覆盖率恒接近 100%）、把没找到当不相关（漏检被划掉）、归因泛泛（只写"数据库覆盖不足"）、
补检空转（换同义词重跑却报遗漏下降）。本题的评分也明确以这三件事与可独立复算为准。

## 好作品

`recall-coverage-audit` 是一套"脚本做机械复算、模型只做判断与归因"的七脚本流水线，安装到
`/skills/weekly-skill` 即可运行，零第三方依赖，全部退出码恒 0：

1. `build_skeleton.py --freeze`：把 case 的参考集/查询/检索记录归一化（对 key 命名不敏感，兼容
   Crossref `DOI` 大写/`title` 数组与 EuropePMC `id+source=MED`）落成骨架与逐条判定行，**落骨架时即冻结分母**
   并写分母台账 `work/coverage_ledger.json`；`unavailable/retracted` 登记但不入分母。
2. `coverage_calc.py`：机械命中判定（DOI/PMID 归一化精确 → 标题归一化精确），写 `items[].hit_status /
   matched_by / matched_query_id / matched_record_ref` 与 `coverage`（含 `extra_records`）；
   分母固定为 `included` 条目，比率由脚本复算。
3. 模型只填三件事：hit 条目的 `rationale/evidence_quote/evidence_location`；每条 miss 恰一条
   `miss_registry`（`category` 六类 + `attribution{query_id,field,source_db,reason}` + `evidence` +
   `needed_action`）；`supplementary`（补检查询 `based_on_category/new_hits/rationale`、`effective`、
   `stop_rule`、`residual_misses`）与 `review` 抽检。
4. `miss_audit.py`：逐条核对遗漏登记完备性与归因可回溯（`query_id` 必须真实存在于查询清单）。
5. `supp_check.py`：复算补检边际收益（`new_hits_total/marginal_gain/post_coverage_rate/post_miss_rate`），
   抓 `effective=true` 但新增命中为 0 的空转、新查询式与原查询实质相同、`new_hits` 含非 miss、残余遗漏无解释。
6. `verify_check.py`：13 项独立复算（C1–C13：分母冻结、items 一一对应、覆盖计数与比率复算、漏检登记与归因、
   补检防空转、hit 证据、claims 引文逐字回证、复核抽检、契约字段、verdict 一致性），回写顶层
   `validator_verdict / self_check / gates / unbacked_numbers`。
7. `schema_guard.py` 守结构；`gain_probe.py` 以正常 vs 退化（ablate）双跑 + 污染反例副本实测校验层增益，
   写 `result.gain_evidence / efficiency`（边界声明：不等于平台基础 Agent 对照）。

**v2 相对上一版（v1）的修复与增强**：v1 交付包只有 3 个脚本（`build_skeleton/coverage_measure/verify_check`），
但 README/worklog/examples 写的是六类枚举与 `coverage/miss_registry/supplementary/items[]` 结构的完整链，
且 `build_skeleton` 不把参考集落入 result（覆盖率分母为 0，需手工补），校验器也只有 4 条弱检查。
v2 做了：① 交付完整七脚本并把 SKILL / README / 脚本 / 示例四处口径统一为六类枚举与同一套键；
② `build_skeleton` 自动冻结参考集与归一化查询/记录（含 Crossref/EuropePMC 形态）；
③ 重写 `verify_check` 为 13 项独立复算 + 逐项 `applied/match` 自检 + 与 `gain_probe` 的细粒度引擎；
④ 枚举别名规范化（旧名 `synonym_not_covered` 等自动归并）；⑤ 补上题面要求的 `SUBMISSION.md`；
⑥ 示例 `example-result.json` 由 v2 链实际跑出（示意、已标注）。

**适用条件**：case 提供（或可识别）参考集与检索记录/查询清单（或可按模板手工登记）。不适用：实时数据库接入、
全文精读、系统综述正式纳排。

## 好效果

本地实测（2026-12-19，Windows / Python 3.13，合成示例 `examples/example-case.json`；示例为虚构文献，
非正式答案）：

| 项 | v1（上一版交付包） | v2 |
|---|---|---|
| 交付脚本 / 文档一致性 | 3 脚本，README 宣称 8 脚本、枚举/字段与脚本冲突 | 7 脚本，SKILL/README/示例/脚本口径一致 |
| 参考集分母落入 result | 否（coverage_calc 得 included=0） | 是（`--freeze` 自动落入 6 条、included=5、1 撤稿不入分母） |
| 示例全链自测 | 3 步后 `verify_check` 判 FAIL（缺 miss 归因与 declared_at） | 7 步全 PASS：coverage 0.6/0.4 → miss_audit PASS → supp_check PASS（补检后 0.8/0.2）→ verify_check 13 项全 OK |
| 校验器独立复算 | 4 条弱检查 | 13 项独立复算 + 台账交叉核对（C4b）+ 5 组 gates |
| 污染反例自测 | 无 | 注入 5 项污染：正常模式判 FAIL 并列 7 条问题、退化模式 PASS → 校验层有效；normal steps=32 vs degraded steps=10 |

对照说明：以上为**本校验层自身**正常 vs 退化模式与污染副本的对照，证明分母冻结、漏检登记、补检防空转、
证据回证四组机制确实能抓错；**不等于**平台基础 Agent 与加载 Skill 的 Agent 的对照——后者由平台在 3 个固定
案例上生成，本包不冒充。边界：机械匹配只覆盖标识符精确与标题归一化精确，近似匹配须 `matched_by=manual`
并写证据；`examples/` 为合成示意，非正式案例结果。
