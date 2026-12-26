# SUBMISSION — stat-analysis-audit v3（challenge-c0e1e220 统计分析与结果解读，第5期 v3 包）

## 好任务

给定统计输出与研究背景，完成统计量复算、结果解读与偏差登记，逐条 finding 带逐字引文与成文报告。

本题真实难点：

1. **引文必须逐字可回原文**：每条 finding / claim 的引文都要与输入材料（`case.json` 或 `/input` 下文本材料）逐字一致，
   空白可容忍，改写、取整、编造不可容忍。基础 Agent 的典型失效是"意思对但字面不对"的引文，或凭记忆写引文。
2. **回证覆盖常常是局部的**：原有 `verify_check.py` 判据明确，但引文回证只覆盖它自己认识的结构与字段；
   缺少一层"把所有 `quote` 拉平逐条回原文比对"的通用审计，嵌套在别的键（如 `report_quotes`、自定义 findings）里的引文容易漏网。
3. **示例自身不自洽**：随包 `examples/example-result.json` 的两条 `quote` 是占位串「示意示例句子（回证）」，并不在 `example-case.json` 中；
   实测 `verify_check.py` 判 FAIL。示例不过校验的包会把错误示范带给运行时的 Agent。

## 好作品

**Skill**：`stat-analysis-audit`。窗口最高分包（极简单点）：`build_skeleton.py` 落骨架 + `stat_recompute.py` 统计复算 + `interpret_rollup.py` 解读汇总 + 5 方面 findings + `verify_check.py` 自检（v2 重写版 62.0 降分，本次回到窗口最高分包只做加法）。

**本轮（v3，2026-12-26，只加不改）三件事**：

- 新增 `scripts/evidence_audit.py`（零依赖，退出码恒 0）：扫描 `result.json` 中所有 `quote / excerpt / quote_text`
  （任意嵌套），去空白规范化后与输入材料逐字比对；来源 = `--case` 的 JSON 字符串 + `--input-root` 下文本类文件
  （json/jsonl/md/txt/csv/tsv/yaml/xml/html/log，单文件 ≤2MB、最多 300 个）+ `--extra`；输出 `n_quotes / n_verified /
  n_unverified / verified_rate`、`unverified` 清单、`per_aspect` 计数；`--ablate` 盲信引文对照臂；`--emit-into` 写
  `result.json.evidence_audit` 独立键；`--selftest` 内置 4 条夹具 + 临时外部材料文件自测。
- `SKILL.md` 末尾追加「交付前证据审计」一节：在 `verify_check.py` 之后（FAIL 修复后再）执行，`unverified` 非空则改回原文
  逐字或降级复核后重跑；不替代 `verify_check.py` 的 PASS/FAIL 判据，审计文件放 `/app/work`。
- 示例自洽修正：`examples/example-result.json` 两条占位引文改为 `example-case.json` 原文逐字，成文报告 `report` 补写至 437 字。

**输入**：`/input/case.json` 与 `/input` 材料。**输出**：`/app/output/result.json`（契约字段 + `result` + `claims` +
`uncertainties` + `changelog` + `self_check/gates/unbacked_numbers/validator_verdict`），审计摘要 `/app/work/evidence_audit.json`。
**适用条件**：与 `stat-analysis-audit` 相同（零第三方依赖、Python 3.8+、无网络；示例为合成示意，非正式答案）。

## 好效果

以下数字全部来自本包 `submission/` 内本地实跑（Python 3.12/3.13，标准库，产物写临时目录）：

| 步骤 | 命令 | 实测结果 |
|---|---|---|
| 修正前校验 | `verify_check.py --result examples/example-result.json --case examples/example-case.json` | `FAIL`：`F01 quote 不在原文（逐字回证失败）`；`report 缺失或不足 200 字` |
| 修正后校验 | 同上 | `PASS`（`problems=[]`） |
| 修正前引文审计（full 臂） | `evidence_audit.py --result examples/example-result.json --case examples/example-case.json --input-root examples` | `n_quotes=2 n_verified=0 verified_rate=0.0`（两条占位引文被抓） |
| 同输入对照臂（ablate） | 同上加 `--ablate` | `n_verified=2/2`（盲信引文）→ `delta_caught_unverified=2` |
| 修正后引文审计（full 臂） | 同上（修正后示例） | `n_quotes=2 n_verified=2 verified_rate=1.0` |
| 审计器自测 | `evidence_audit.py --selftest` | `PASS`（full 2/4、ablate 4/4、喂入临时外部材料文件后 3/4） |

**机制消融对照（同输入两臂，只关回证开关）**

| 臂 | 开关 | 修正前示例 | 修正后示例 | 抓出未回证引文数 |
|---|---|---|---|---|
| full | 默认 | 0/2 verified | 2/2 verified | 2（修正前） |
| ablate | `--ablate` | 2/2 verified | 2/2 verified | 0 |

**诚实边界**：`--ablate` 是机制消融（同输入只关回证开关），不是平台「基础 Agent vs 参赛 Skill」的白板对照；
`examples/` 为合成示意（虚构），非正式答案；`evidence_audit.py` 是附加审计层，不替代 `verify_check.py` 判据。
