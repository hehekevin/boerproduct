---
name: exp-param-optimize
description: 实验参数优化建议技能（v2 候选方案比较增强版）。给定研究目标、材料（设备/规格/安全阈值）与前瞻性机时/耗材合同，产出一份可执行参数方案：关键参数可行域（上下限+步进+依据）、响应指标口径、搜索策略、成本时间权衡，并对题面要求的 3 个版本化候选方案做真实算术校验与确定性比较推荐。核心新增 plan_compare.py 把「3 候选方案 audit（current 落域+约束 AST 真求值）/ 统一可比字段两两对比 / 确定性推荐 / 成本分解」下沉为脚本（恒 0 模型请求）；param_check.py 用受限 AST 求值器做真实算术（不靠文字自述）；verify_check.py 机检四方面覆盖+候选比较+数字回证；gain_probe.py 双跑证明机检增益。Use when the task asks to generate, compare and optimize experimental parameter plans under concrete equipment/material/cost constraints and deliver an executable recommendation with traceable rationale.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作运行 `build_skeleton.py`，写含 output_contract 全字段 + case_id 的 result.json。此后 result.json 必须存在且可解析。
2. **候选方案比较必做**：题面要求对 3 个版本化候选方案做比较。机械比较（audit/compare/recommend/cost）一律跑 `plan_compare.py`，模型只补语义解释与方案边界；不许手工手写 ranking。
3. **真实算术**：current 落域 + 约束表达式求值一律走 AST 求值器（param_check / plan_compare），文字自述不能替代实际运行证据。
4. **四方面必覆盖**：关键参数可行域 / 响应指标 / 搜索策略 / 成本时间权衡 都要产出。
5. **失败也交付**：任何中断仍写 result.json；脚本退出码恒 0，判据看 verdict。

## 定位与约定
锁定的子场景：给定研究目标 + 材料 + 前瞻性合同，对每案 3 个候选方案做可行域校验与比较，产出可执行推荐。材料缺失、约束冲突照实登记，不补造。
- 输入：`/input/case.json`（research_question + materials + prospective_contracts + output_contract）、`task.md`。以实际文件为准。
- 工作区 `/app/work`；产物 `/app/output/result.json`。预算 64 请求/900 秒；仅标准库。
- 脚本定位以 skill_marker.json 校验。

## 五步流程

### Step 0 — 落骨架（脚本，必做）
```bash
python3 /skills/weekly-skill/scripts/build_skeleton.py --case /input/case.json \
  --input-root /input --out /app/output/result.json --work-dir /app/work
```

### Step 1 — 识别关键参数 + 候选方案语义抽取（2-4 次响应，广度优先）
- `result.parameters[]` 3-6 个关键参数（name/current/range/unit/basis/step/source_ref）。
- `result.candidate_plans[]` 至少 3 个版本化候选方案，每个含 parameters/constraints/cost_tradeoff/goal。
- `result.response_metric` / `result.search_strategy` / `result.cost_tradeoff` 四方面齐备。

### Step 2 — 候选方案真实算术校验（脚本，0 请求）
```bash
python3 /skills/weekly-skill/scripts/plan_compare.py --audit-plans /app/work/candidate_plans.json > /app/work/audit.json
python3 /skills/weekly-skill/scripts/plan_compare.py --compare /app/work/candidate_plans.json > /app/work/compare.json
python3 /skills/weekly-skill/scripts/plan_compare.py --cost /app/work/candidate_plans.json > /app/work/cost.json
python3 /skills/weekly-skill/scripts/plan_compare.py --recommend /app/work/candidate_plans.json > /app/work/recommend.json
```
回填 `result.candidate_plans`（含 audit）、`result.plan_compare`（ranking + recommended + matrix）。

### Step 3 — 单一当前方案数值校验 + 写成文方案
```bash
python3 /skills/weekly-skill/scripts/param_check.py --result /app/output/result.json --emit-into
```
写 `result.plan_report`（≥200 字）：①研究目标 ②关键参数与可行域 ③响应指标 ④搜索策略 ⑤候选方案比较结论（推荐哪个、为什么）⑥成本权衡 ⑦风险与待确认。

### Step 4 — 增益双跑 + 自检（脚本）
```bash
python3 /skills/weekly-skill/scripts/gain_probe.py --result /app/output/result.json --emit-into
python3 /skills/weekly-skill/scripts/verify_check.py --result /app/output/result.json \
  --case /input/case.json --out /app/work/verify_check.json --emit-into
```
判据看 validator_verdict；FAIL 则修复→重跑直到 PASS。

## 输出 schema（result.json 顶层契约字段 + result 核心键）
```json
{
  "case_id":"…","status":"answered|partial|input_error",
  "result":{
    "research_question":{},
    "parameters":[{"name","current","range","unit","basis","step","source_ref"}],
    "candidate_plans":[
      {"plan_id":"A","goal":"…","parameters":[…],"constraints":[…],
       "cost_tradeoff":{"machine_hours","consumables","sample_count","throughput"},
       "response_metric":{}}],
    "plan_compare":{"matrix":[],"ranking":[{"rank","plan","feasible","violations","basis"}],"recommended":{}},
    "response_metric":{},"search_strategy":{},"cost_tradeoff":{},
    "constraints":[],"feasibility_check":{},
    "plan_report":"…(≥200字)",
    "risks":[],"confirmations":[],
    "run_status":{"state":"…"},"verdict":"…","verdict_basis":"…"
  },
  "claims":[],"uncertainties":{},"changelog":[]
}
```

## 校验器会抓的错（verify_check.py + plan_compare.py + param_check.py）
1. candidate_plans 缺失或 <2 个方案（题面要求 3 个版本化候选方案比较）。
2. 某方案缺 parameters 或缺 cost_tradeoff。
3. plan_compare.ranking 缺失或引用不存在的方案。
4. parameters 数不在 [3,6]；缺字段或 current 越界。
5. response_metric / search_strategy / cost_tradeoff 任一方面缺失；plan_report <200 字。
6. 约束表达式不可求值 / 不成立 / 引用不存在参数（AST 真求值）。

## 异常处置
| 场景 | 处置 |
|---|---|
| 材料/规格缺失 | material_gaps 登记 + confirmations pending，不脑补 |
| 约束冲突（温度 vs 耐温） | violations 如实记 + verdict=infeasible + 转人工 |
| 无可行解 | verdict=infeasible + reason + fallback |
| 仅有单方案可比较 | plan_compare.n_plans=1 + 理由，不做伪比较 |
| 校验 FAIL | 修复后重跑；修不了如实登记，绝不中断交付 |

## 已知限制
- 可行域/约束取自输入登记；算术校验属前瞻性规划口径，不冒充实测数据或供应商确认。
- 比较推荐是「可行>约束满足>成本低」的确定性规则，非多目标帕累托最优化。
- gain_probe 是校验层两模式对照，非平台白板对照；平台对照由平台生成。
- examples/ 为合成示意（虚构），非正式答案。