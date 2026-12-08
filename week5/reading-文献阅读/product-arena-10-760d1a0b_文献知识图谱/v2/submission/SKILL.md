---
name: lit-kg-builder
description: Build an evidence-grounded knowledge graph from scientific papers with a deterministic, verifiable pipeline. Scripts do the auditable ground work (input inventory, alias normalization, source binding, CSV/JSON export, neighbor/predicate/cross-paper/negation queries, mechanical verification, normal-vs-degraded gain probing) while the model supplies semantic extraction; every entity and triple carries source_id, JATS paragraph_id and a verbatim quote that the verifier re-verifies against the source text. Use when building a knowledge graph from papers, extracting entities and relations with evidence, aligning aliases across papers, or answering graph queries that cite the source text. Triggers on /input/case.json, corpus-manifest.json, primary-material.json, secondary-material.json, material.json, or requests mentioning knowledge graph, entity relation extraction, triples, or 实体关系抽取/知识图谱.
---

# 文献知识图谱构建 Skill（lit-kg-builder）

## 强制执行协议（最高优先级）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作跑 `build_skeleton.py`，写含 case_id + output_contract 全字段的 result.json；此后 result.json 必须存在且可解析。
2. **语义抽取靠模型，机检靠脚本**：哪些是实体/关系/方向是模型的活（读原文判断）；别名归一、来源绑定、CSV 同源、查询、复核是确定性脚本的活，脚本产出才能被 `verify_check.py` 机械复核。
3. **证据回证硬约束**：每个实质节点/边必须有 source_id + 组织方 JATS paragraph_id + 原文短引（≤60 字），quote 逐字摘录；没有证据不许建边。这不是 PDF 页码，禁止自造页码。
4. **跨篇不融合**：每条边只属于一个 source_id；两篇的条件/样本/数值不得合成一条。同名通用术语默认不合并，进 conflicts；仅显式同指依据才合并。
5. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 validator_verdict。
6. **预算保护**：模型请求靠近 44 次或 700 秒即停止，落盘已完成的诚实部分结果。

## 定位与约定
- 输入：`/input/case.json`（case_id + output_contract）、`task.md`、`corpus-manifest.json`、`material.json`、`primary-material.json`、`secondary-material.json`，以实际文件为准。
- 输出：`/app/output/result.json`（含 case_id、result、evidence、status、uncertainties、change_record）。工作区 `/app/work`。预算 64 请求 / 900 秒；仅标准库。
- 脚本定位：`find /skills /app -name build_skeleton.py` 命中 `scripts/build_skeleton.py` 才采用。

## 五步流程

### Step 0 — 落骨架 + 输入盘点（必做）
```bash
python3 <skills>/scripts/build_skeleton.py --case /input/case.json \
  --input-root /input --out /app/output/result.json --work-dir /app/work
```
产出 result.json 骨架 + `/app/work/papers.json`（论文段落池，每段 source_id/paragraph_id/text）+ `/app/work/ledger.json`（契约字段台账）。

### Step 1 — 语义抽取（模型 1~2 次响应，输出交脚本）
读 papers.json，按 resources/types.md 的类型体系抽实体、resources/triple-spec.md 的 schema 抽关系，结果写 `/app/work/llm_entities.json`（数组）与 `/app/work/llm_triples.json`（数组）。每个实体/三元组带 source_id、paragraph_id、逐字 quote、attribution、stance、confidence、condition。若模型来不及精抽，脚本的通用正则打底仍能产出可复核的结构。

### Step 2 — 别名归一 + 来源绑定 + 导出（必做脚本）
```bash
python3 <skills>/scripts/kg_extract.py --work /app/work --out /app/output/result.json
```
吸收 LLM 精抽（优先）或通用正则打底；分配 entity_id/triple_id；别名归一消重；同名异义登记 ambiguous；导出 nodes.csv / edges.csv / triples.json（同源）。

### Step 3 — 图谱查询（≥3 个，必做脚本）
```bash
python3 <skills>/scripts/kg_query.py --work /app/work --out /app/output/result.json
```
Q1 一跳邻域 / Q2 谓词过滤 / Q3 跨篇对照（进 conflicts）/ Q4 否定与低置信，全部真实执行、结果附原文定位。

### Step 4 — 自检（必做脚本）
```bash
python3 <skills>/scripts/verify_check.py --result /app/output/result.json \
  --case /input/case.json --work-dir /app/work --emit-into
```
判据看 validator_verdict；FAIL 则按 problems 修复→重跑直到 PASS。

可选（增益证据）：
```bash
python3 <skills>/scripts/gain_probe.py --result /app/output/result.json --work-dir /app/work --emit-into
```

## 输出 schema（result.json 顶层 + result 核心键）
```json
{
  "case_id":"…","status":"answered|partial|input_error|failed",
  "result":{
    "entities":[{"entity_id":"P1-E01","mention":"…","normalized_name":"…","type":"method",
      "aliases":[],"source_id":"P1","evidence":[{"paragraph_id":"p3","quote":"…≤60字"}],
      "attribution":"self_reported|cited_other|unclear","note":""}],
    "triples":[{"triple_id":"P1-T001",
      "subject":{"entity_id":"P1-E01","name":"…","type":"method"},"predicate":"uses",
      "object":{"entity_id":"P1-E02","name":"…","type":"dataset"},
      "direction":"subject_to_object","condition":"","stance":"affirmed","confidence":"high",
      "evidence":{"source_id":"P1","paragraph_id":"p12","quote":"…"},
      "attribution":"self_reported","note":""}],
    "merges":[],"conflicts":[],"queries":[],
    "ambiguous":[],"gain_evidence":{}
  },
  "evidence":[],"uncertainties":{"summary":"…"},
  "unreported":[],"limitations":[],"outputs":{},"change_record":[]
}
```

## 校验器会抓的错（verify_check.py）
1. 契约字段缺失或 case_id 缺失；2. 实体无证据或类型非法；3. 三元组引用幽灵实体或谓词非法；4. quote 无法在输入原文回证；5. entity_id 重复；6. 查询不足 3 个；7. CSV 与 JSON 行数不一致。

## 异常处置
| 场景 | 处置 |
|---|---|
| 论文缺失/PDF 无文本层 | 不编造内容；status=partial/failed，原因写 limitations |
| 实体类型超出体系 | type=other 加 note |
| 否定句/比较句 | stance/方向按原文，拿不准 confidence=low |
| 跨篇同名 | 默认不合并，进 conflicts；仅显式依据合并 |
| 查询无结果 | 如实返回空列表并说明检索范围 |
| 预算耗尽 | 落盘已完成的 result.json（status 诚实），放弃未开始步骤 |

## 增益对照与诚实边界
`gain_probe.py` 对同一 result.json 跑两遍：正常模式（六项机检全开）vs 退化模式（`--ablate all`）。污染反例自测把四类污染（丢证据/幽灵实体/非法谓词/查询不足）注入副本，正常模式须抓到、退化模式漏检。**重要边界**：这是校验层两模式对照，**不等于**平台「基础 Agent vs 参赛 Skill」白板对照；平台对照由平台生成，本探针不代替、不冒充。

## 资源文件
- resources/types.md：实体/关系类型体系与方向规则（唯一事实源）
- resources/triple-spec.md：三元组 schema、证据定位、建边禁忌
- resources/normalization.md：别名归一与跨篇消歧规则
- resources/result-template.json：result.json 模板
- resources/checklist.md：交付自检清单
- scripts/：build_skeleton.py / kg_extract.py / kg_query.py / verify_check.py / gain_probe.py（纯标准库，退出码恒 0）

## 已知限制
- 不做 OCR、不推断缺失的底层临床/实验数据；扫描件如实标注。
- 不把自建编号当 PDF 页码；正文行内公式/上下标线性化后保留原样。
- examples/ 为合成示意输出，非正式案例结果。