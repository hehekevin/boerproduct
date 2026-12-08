---
name: nanopub-assertion-extractor
description: Extract scientific assertions from a research paper and package each as a standards-compliant four-graph nanopublication (TriG with head/assertion/provenance/pubinfo), every assertion carrying a verbatim evidence quote and exact source location. A deterministic script pipeline does the auditable ground work — sentence+connective assertion splitting with kinds tagging, hedging-gate strength grading (may-never-written-as-definitive), minimal-evidence binding via bilingual term-overlap, four-graph TriG export, and eight-point mechanical verification plus normal-vs-degraded gain probing — while the model supplies semantic judgment on subject/relation/direction. Use when reading a paper/abstract to produce nanopublications, machine-readable RDF/TriG assertions, claim decomposition with evidence binding, or assertion-source comparison tables. Triggers on /input/case.json, papers/abstracts, and requests for nanopublication, assertion extraction, evidence binding, RDF/Turtle/TriG, provenance, or 断言抽取/证据绑定/知识单元.
---

# Nanopublication 论断抽取与打包 Skill

## 强制执行协议（最高优先级）
1. **第 0 步先落骨架**：读 `/input/case.json` 后先跑 `build_skeleton.py`，写含 case_id + output_contract 全字段的 result.json；此后 result.json 必须存在且可解析。
2. **拆分/打底靠脚本，语义判断靠模型**：句子切分、hedging 强度分级、证据词重叠定位、四图 TriG 导出、八项机检全部由纯标准库脚本完成（0 模型请求）；模型只负责补充 subject/predicate/object 的语义方向与 relation_map 的措辞映射理由。
3. **hedging 闸门硬约束**：原文含 hedging 词的断言，`maybe increase` 不得写成 `increase`，`associated with` 不得升格 `causes`；`assertion_strength` 取保守最低强度，脚本 `nano_extract` 自动判定并写进 assertions.json。
4. **证据最小充分硬约束**：每条 supported/partial 断言必须有逐字 `evidence_quote`（≤300 字）+ `evidence_location`（paragraph/page）；找不到证据标 `unsupported` 并进 `uncertainties`，绝不编造、不进入 nanopub。
5. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 `validator_verdict`。
6. **预算保护**：模型请求靠近 44 次或运行 700 秒即停止，落盘已完成的诚实部分结果。

## 定位与约定
- 输入：`/input/case.json`（case_id + output_contract，可能内嵌结论文本）、`task.md`、以及来源材料（`source.json` / `material.json` / `papers.json` 或 case.json 内嵌段落），以实际文件为准。
- 输出：`/app/output/result.json`（含 case_id、result.assertions、result.statistics、validator_verdict、uncertainties）+ `nanopubs.trig` + `assertion-source-table.md`。工作区 `/app/work`。
- 预算 64 请求 / 900 秒；仅 Python 标准库。脚本定位用 `find /skills /app -name <script> | head -1` 时须校验命中 `scripts/` 目录才采用。

## 六步流程

### Step 0 — 落骨架 + 输入盘点（必做，0 请求）
```bash
python3 <skills>/scripts/build_skeleton.py --case /input/case.json \
  --input-root /input --out /app/output/result.json --work-dir /app/work
```
产出 result.json 骨架 + `/app/work/source.json`（论文元数据 + 结论文本 + 段落池）+ `/app/work/ledger.json`。

### Step 1 — 断言拆分 + hedging 判定 + 证据绑定（必做，0 请求）
```bash
python3 <skills>/scripts/nano_extract.py --work /app/work --out /app/output/result.json
```
按句子级 + 并列/因果/转折连接词二次切分，每条标注 kinds 与 falsifiable；hedging 闸门自动分级；中英扩展词重叠定位最小证据 excerpt、标 support。产出 `/app/work/assertions.json` 并回填 result.json。

### Step 2 — 四命名图 TriG 导出 + 对照表（必做，0 请求）
```bash
python3 <skills>/scripts/nano_export.py --work /app/work --out-dir /app/output \
  --result /app/output/result.json
```
只把 support != unsupported 的断言导出为标准四图 nanopublication，产出 `nanopubs.trig` + `assertion-source-table.md`。

### Step 3 — 结构校验（必做，0 请求）
```bash
python3 <skills>/scripts/validate_np.py /app/output/nanopubs.trig
```
四图齐全非空、head 三属性、provenance 七要素、pubinfo 三要素、花括号配平。

### Step 4 — 八项机械复核（必做，0 请求）
```bash
python3 <skills>/scripts/verify_check.py --result /app/output/result.json \
  --work-dir /app/work --emit-into
```
判据看 `validator_verdict`；FAIL 则按 problems 修复后重跑直到 PASS。

### Step 5 — 增益证据（可选，0 请求）
```bash
python3 <skills>/scripts/gain_probe.py --result /app/output/result.json \
  --work-dir /app/work --emit-into
```

## 输出 schema（result.json 顶层 + result 核心键）
```json
{
  "case_id":"…","status":"success|partial|failed",
  "result":{
    "source_paper":{"title":"…","authors":[],"year":"","doi_or_identifier":"","n_paragraphs":N},
    "assertions":[
      {"id":"NP001","statement":"…","kinds":["numeric"],"falsifiable":true,
       "assertion_strength":"definitive|suggestive|conditional|correlational",
       "hedging_markers":["none"],"evidence_quote":"…","evidence_location":{"paragraph":2,"page":"4"},
       "overlap":0.62,"support":"supported|partial|unsupported","evidence_type":"direct|inferred"}
    ],
    "outputs":{"trig_file":"nanopubs.trig","comparison_table":"assertion-source-table.md","nanopub_count":N},
    "statistics":{"candidates_extracted":N,"n_supported":N,"n_partial":N,"n_unsupported":N},
    "validator":{"verdict":"PASS","problems":[]},
    "gain_evidence":{}
  },
  "evidence":[],"uncertainties":[],"unreported":[],"limitations":[],
  "nanopub_uri_note":"占位 URI，未签名未注册","validator_verdict":"PASS","change_record":[]
}
```

## 校验器会抓的错（verify_check.py 八项）
1. 契约字段缺失 / case_id 无；2. 断言清单为空；3. 复合句整段塞入（compound_blob）；4. supported/partial 断言缺证据或定位；5. 证据引文无法在来源段落回证；6. 含 hedging 词却标 definitive（hedge 漏判）；7. nanopubs.trig 缺失或四图结构畸形；8. unsupported 断言泄漏进正式 nanopub 计数。

## 异常处置
| 场景 | 处置 |
|---|---|
| 材料无文本层/扫描件 | 不 OCR、不编造；status=partial/failed，原因写 limitations |
| 原文断言模糊无法单义化 | 进 uncertainties，引原文注明模糊点；只输出能拆清的清晰部分 |
| 断言找不到支撑片段 | 标 unsupported，进 uncertainties，不进入 nanopub |
| 断言与证据冲突 | 以原文为准回改断言文本；矛盾表述整体记 uncertainties 不输出 |
| 断言含数值/单位/区间 | 逐字保留（含精度区间符号），进 kinds=numeric |
| 疑似引用他人结果 | 不输出为本文论断，进 unreported |
| 证据跨图表 | evidence_quote 引正文文字，location 记图号，evidence_type=inferred 写推理步骤 |
| 多篇来源 | 每条断言的 provenance 只绑定直接支撑它的那篇 |

## 增益对照与诚实边界
`gain_probe.py` 对同一 result.json 跑两遍：正常模式（六项机检全开）vs 退化模式（`--ablate all`）。污染反例把四类典型错误（丢证据/丢 case_id/hedge 漏判/空断言）注入副本，正常模式抓到、退化漏检。**重要边界**：这是校验层两模式对照，**不等于**平台「基础 Agent vs 参赛 Skill」白板对照；平台对照由平台生成，本探针不代替、不冒充。

## 资源文件
- references/nanopub-structure.md：四命名图结构与 npex: 字段清单
- references/turtle-templates.md：TriG 模板与序列化红线
- references/assertion-extraction-spec.md：粒度判据、hedging 词表、受控关系词表
- references/result-json-template.md / self-check.md / common-errors.md / example-case.md
- scripts/：build_skeleton / nano_extract / nano_export / validate_np / verify_check / gain_probe（纯标准库，退出码恒 0）

## 已知限制
- 正则打底为保底路径，subject/predicate/object 语义方向建议由模型精抽补充（写进 assertion 的 relation_map 字段）。
- URI 为离线占位（https://w3id.org/np/LOCAL/…），不做密码学签名与 trusty URI，不伪造正式 purl.org/np URI。
- 词重叠为启发式证据定位，最终以逐字 quote 回证为准；不 OCR、不推断缺失数据。examples/references 里的示例为合成示意，非正式案例结果。