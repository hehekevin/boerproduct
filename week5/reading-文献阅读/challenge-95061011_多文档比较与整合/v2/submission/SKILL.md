---
name: doc-compare-r4
description: 多文档比较与整合技能（r4 脚本先行增强版）。字段先对齐、口径随值走、冲突归因到条件、每格可回原文。读 /input/comparison-workorder.json 与全部语料文档，建统一字段字典，逐格抽取绑定 source_document_id+paragraph_id 逐字 quote；核心新增确定性引擎 compare_engine.py 把「矩阵组装 / 六维可比性 / 方向冲突归因候选」下沉为脚本（恒 0 模型请求），模型预算只留给语义抽取与裁决；pairwise 两两比较矩阵每格双文档逐字引文（查得回）；conflicts 带归因维度标签；coverage 统计块一眼核验；gain_probe.py 双跑证明机检增益。Use when the task asks to compare and integrate multiple papers into a common-field comparison matrix with per-cell provenance, pairwise verdicts, comparability gating and conflict attribution.
---

# doc-compare-r4 — 多文档比较与整合（脚本先行）

一句话：**字段先对齐、口径随值走、冲突归因到条件、每格可回原文**；机械活交给确定性引擎，模型预算只留给语义抽取与裁决。

## ⚠️ 强制执行协议（最高优先级，先读完本节再执行任何流程）

1. **第 0 步先落骨架**：读完 /input/case.json 后第一个写盘动作就是写 /app/output/result.json 骨架（case_id + output_contract 每键 + status="partial" + result 内预留 matrix/pairwise/comparability/synthesis/coverage）。此后任何时刻 result.json 必须存在且可解析。
2. **字段一个不缺**：result.json 最终必须含 output_contract 全部键；某项无法产出时保留键填 unknown/[]/说明，不复删键、不编造。
3. **脚本先行**：矩阵组装、六维可比性、方向冲突归因候选一律跑 compare_engine.py（0 模型请求）；模型只做「逐格语义抽取 + 冲突归因裁决」。不许手工手写 matrix/verdict。
4. **广度优先**：先让全部产物以最小合格版存在，再对高价值部分加深。禁止在单一产物耗尽预算。
5. **预算保护**：模型请求 ≥48 次或运行 ≥700 秒立即停止新增，用现有中间结果收尾。每次写 result.json 覆盖为最新完整状态。
6. **失败也交付**：任何中断仍写 result.json（status 如实降级 + 中断位置 + 已完成部分），绝不让 /app/output 缺 result.json。

## 输入与输出契约

- 输入：/input/case.json（output_contract + case_id）、/input/comparison-workorder.json（documents[] + fields[] + comparison_dimensions）、全部语料文档、task.md。以实际文件为准。
- 工作区 /app/work；产物 /app/output/result.json（含 output_contract 全部键 + case_id）。
- 预算 64 模型请求 / 900 秒 / 单响应 16384 token；依赖 Python 3 标准库。

## 线性流程（5 步，按序执行）

### Step 1 — 抄契约，落骨架
1. `cat /input/case.json` 提取 output_contract 全键名 + case_id；`cat /input/comparison-workorder.json` 提取 documents[] / fields[] / comparison_dimensions[]；`ls /input/` 确认语料全集。
2. 写 /app/output/result.json 骨架：case_id + output_contract 每键 + status="partial"。

### Step 2 — 字段字典对齐（1 次响应）
按七组（对象/数据/方法/条件/指标/结论/局限）为每个 field_id 写 definition/group/unit_expectation/aliases（各文档叫法→标准字段，不做含义偷换）。写入 result.field_dictionary。

### Step 3 — 逐篇逐格抽取 papers.json（2-3 次响应）
逐文档 × 逐字段抽取，每格写 `{field_id, source_document_id, value, units, context, cell_status, evidence{source_document_id,paragraph_id,quote 逐字}, incomparable_reason}`。
- cell_status 枚举 reported / not_reported / not_comparable（有值但口径不符保留原值+incomparable_reason，不删格）。
- 每格 units、数据集版本、样本量、指标口径随值记录（填得准）；evidence 必含逐字 quote + paragraph_id（查得回）。
- 产出 /app/work/papers.json。

### Step 4 — 脚本先行组装 + 模型裁决（约 3 次响应）
```bash
python scripts/compare_engine.py --matrix /app/work/papers.json > /app/work/matrix.json
python scripts/compare_engine.py --comparable /app/work/papers.json > /app/work/comparable.json
python scripts/compare_engine.py --conflicts /app/work/papers.json > /app/work/conflicts.json
```
- matrix.json 的 matrix 回填 result.matrix；coverage 块同步回填。
- 模型据 comparable.json 补 pairwise（每对文档 × 每维度一条 `{pair,dimension,verdict same|partial|different|not_judged,note,evidence[双方逐字引文]}`；verdict≠not_judged 强制双文档引文，not_judged 写原因）。
- 模型据 conflicts.json 的方向冲突候选按原文裁决 attribution（sample/method/metric/condition/object/scope/unattributable），把 conflicts 回填 synthesis.conflicts（每条 quotes ≥2 条来自不同文档）。
- pooled 恒 false；不同数据集/材料/口径绝不合并定量综合。未报告与不可比格全保留，原因进 uncertainties。

### Step 4.5 — 增益双跑（0 请求）
```bash
python scripts/gain_probe.py --papers /app/work/papers.json --result /app/output/result.json --emit-into
```
正常（引擎+校验全开）vs 退化（--ablate 关闭）真跑两遍 + 五类污染反例（漏格/缺 evidence/单文档引文/混池/同文档冲突）自测，写 result.gain_evidence。

### Step 5 — 校验收尾
```bash
python scripts/check_result.py --result /app/output/result.json --workorder /input/comparison-workorder.json --case /input/case.json --out /app/output/check_report.json
```
- 非 0 退出码逐条回填后重跑。回填 coverage 统计块。claims 每条跨文档结论对应 `{claim_id,text,kind,source_id,location,evidence[≥2 条不同文档引文]}`。status 如实：answered/partial/insufficient_evidence/input_error。

## 输出 schema（result.json 关键块）
```json
{
  "case_id":"…", "status":"…",
  "result": {
    "field_dictionary": [{"field_id","definition","group","unit_expectation","aliases"}],
    "matrix": [{"field_id","source_document_id","value","units","context","cell_status",
                "evidence":{"source_document_id","paragraph_id","quote"},"incomparable_reason"}],
    "pairwise": [{"pair":["A","B"],"dimension","verdict","note","evidence":[双方逐字引文]}],
    "comparability": {"task","metric","units","material","pollutant","budget",
                      "comparable_subset":[],"pooled":false},
    "synthesis": {"consistent":[],"partial":[],"conflicts":[
        {"what","docs","attribution","attribution_dimension","quotes":[≥2 不同文档]}]},
    "coverage": {"cells","reported","not_reported","not_comparable","pairwise_records","conflicts","claims"}
  },
  "claims":[{"claim_id","text","kind","source_id","location","evidence":[≥2 不同文档引用]}],
  "uncertainties":{"unreported":[],"unverifiable":[],"conflicts":[],"human_review":[],"summary":"…"},
  "changelog":[]
}
```

## 校验器会抓的错（check_result.py + compare_engine.py）
1. 工单文档 × 字段全覆盖（漏格=FAIL）；reported 格缺 evidence=FAIL。
2. not_comparable 格缺 incomparable_reason=FAIL。
3. pairwise verdict≠not_judged 但 evidence<2 条或两方同一文档=FAIL。
4. conflicts 每条引文<2 条或全部同一文档=FAIL。
5. pooled=true 但 comparable_subset<2 篇=FAIL（引擎恒 pooled=false）。
6. 跨文档 claim evidence<2 条=FAIL。
7. coverage 数值与实际 matrix/pairwise/conflicts 不符=FAIL。

## 异常处置

| 异常 | 处置 |
|------|------|
| PDF 解析失败 | 记 uncertainties.unverifiable；可用文本继续；相关格标 not_reported |
| 图表无法读取 | 格标 not_reported，context 注明"图表不可读" |
| 主题不相关 | status=insufficient_evidence，写明不相关原因 |
| 同一论文多版本 | 取最新版，旧版差异记 uncertainties |
| 矛盾无法归因 | conflicts 保留双方引文，attribution_dimension="unattributable"，记 human_review |
| 语料缺段落编号 | 按章节标题定位，paragraph_id 注 "section:xxx"，粒度下降如实记录 |
| 工单字段与语料不匹配 | 保留全部工单字段，缺值格标 not_reported，原因记 uncertainties |
| 仅 1 篇文档 | pairwise 置空，uncertainties.summary 说明单文档不构成比较，status=partial |

## 最小调用示例（示意，非正式案例结果）
```bash
python scripts/compare_engine.py --matrix /app/work/papers.json      # → {"schema":"compare/matrix@2", ...}
python scripts/compare_engine.py --comparable /app/work/papers.json  # → {"verdicts":[...]}
python scripts/compare_engine.py --conflicts /app/work/papers.json   # → {"conflicts":[...]}
python scripts/check_result.py --result resources/example-result.json \
  --workorder resources/example-workorder.json --out /tmp/check_report.json   # → PASS
```
示意输出节选（完整见 resources/example-result.json，**仅说明接口**）：
- matrix 格：`{field_id:"max_adsorption_capacity",source_document_id:"DOC-A",value:312.5,units:"mg/g",cell_status:"reported",evidence:{quote:"…312.5 mg/g"}}`
- pairwise：`{pair:["DOC-A","DOC-B"],dimension:"material",verdict:"different",evidence:[DOC-A 引文,DOC-B 引文]}`
- conflicts：`{what:"吸附量差异",attribution_dimension:"object",quotes:[双方引文]}`

## 已知限制
- 依赖语料段落编号；无编号按章节定位，溯源粒度下降。
- 指标同名不同义靠字段字典 + 六维可比性拦截；语义误判风险存在，冲突格建议人工复核。
- 方向冲突归因是引擎给候选、模型裁决两步；模型裁决不可核时保留 unattributable。
- 5-10 篇稳定运行（pairwise 对数 × 维度数，10 篇 × 6 维 = 270 条属预算内）；>15 篇建议按维度分批。