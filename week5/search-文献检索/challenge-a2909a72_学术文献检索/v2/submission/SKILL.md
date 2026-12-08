---
name: lit-search-r2
description: 学术文献检索技能（脚本先行增强版）。围绕科研问题检索并筛选文献，输出可追溯候选集、排序/筛选依据与遗漏说明。核心新增确定性引擎 search_engine.py 把「真实响应的书目抽取 / 三级去重 / 关键词扩展 / rubric 稳定排序 / 冻结参考集覆盖度」下沉为脚本（恒 0 模型请求），模型预算只留给相关性裁决与纳排理由；每条结果保留 source_db 与原始查询，绝不编造材料外文献；verify_check.py 逐条核验真实性/追溯/覆盖度分母诚实；gain_probe.py 双跑证明机检增益。Use when the task asks to search and screen academic literature for a research question and deliver a traceable candidate set with ranking, screen rationale and omission notes.
---

# lit-search-r2 — 学术文献检索（脚本先行）

一句话：**只从材料抽真实文献、每条可回溯到来源库与原始查询、覆盖度分母冻结不反推**；机械活交给确定性引擎，模型预算只留给相关性判断与纳排理由。

## ⚠️ 强制执行协议（最高优先级，先读完再执行）

1. **第 0 步先落骨架**：读完 /input/case.json 后第一个写盘动作就是跑 `build_skeleton.py`，落 result.json 骨架（case_id + output_contract 每键 + status="partial"）。此后任何时刻 result.json 必须存在且可解析。
2. **只抽真实文献**：候选记录一律来自材料里真实的 Crossref/EuropePMC/OpenAlex 响应、BibTeX/RIS 或 DOI 文本，用 search_engine.py 确定性抽取；**材料里没有的文献绝不写入**。真实的缺失标注 uncertainty，status 如实降级。
3. **脚本先行**：书目抽取、去重、关键词展开、排序、覆盖度一律跑 search_engine.py（0 模型请求）；模型只做「研究问题→检索范围→相关性裁决→纳排理由→search_report」。
4. **每条可回溯**：每条结果带 source_db + 命中的 query_id / query_string；结果集与排序都必须能由他人复算。
5. **广度优先**：先让全部产物以最小合格版存在，再对高价值部分加深；禁止在单一产物耗尽预算。
6. **预算保护**：模型请求 ≥48 次或运行 ≥700 秒立即停止新增，用现有中间结果收尾。
7. **失败也交付**：任何中断仍写 result.json（status 如实降级 + 中断位置 + 已完成部分），绝不让 /app/output 缺 result.json。

## 输入与输出契约

- 输入：/input/case.json（output_contract + case_id）、task.md、全部科研材料（9 篇真实文档 + Crossref/EuropePMC 真实响应 + 引用图 + 检索工作流 + 增量导入状态）。以实际文件为准。
- 工作区 /app/work；产物 /app/output/result.json（含 output_contract 全部键 + case_id）；可编辑中间产物留 /app/output。
- 预算 64 模型请求 / 900 秒 / 单响应 16384 token；依赖 Python 3 标准库；提交总计 ≤50 个 UTF-8 文本文件 / 单文件 500KB / 2MB，无 symlink。

## 线性流程（6 步，按序执行）

### Step 1 — 抄契约，落骨架
```bash
python3 scripts/build_skeleton.py --case /input/case.json --input-root /input \
    --out /app/output/result.json --work-dir /app/work
```
读 /input/case.json 提取 output_contract 全键 + case_id；盘点全部材料（path/kind/bytes/has_text）；若材料里含真实 JSON 响应，预抽书目写 /app/work/records.json。结果 JSON 打到 stdout，确认 case_id 与 contract_keys。

### Step 2 — 明确研究问题与检索范围（1 次响应）
据 case.json 的 research_question/task 与 materials，写 result.research_question、result.scope{query_plan, databases, year_range, include_types}；把复杂问题拆成**多轮查询规划**（一轮一个子问题，每轮记录 query_id + query_string + 目标数据库），写 result.queries[]。范围写进 search_report 的开头。

### Step 3 — 脚本抽取 + 三级去重（0 请求）
```bash
python3 scripts/search_engine.py --extract-records /app/work/materials.json > /app/work/extracted.json
python3 scripts/search_engine.py --dedupe /app/work/records.json > /app/work/deduped.json
```
- materials.json 由 build_skeleton 已产出的 material 文本整理；extract-records 从 Crossref/EuropePMC/OpenAlex/BibTeX/RIS/DOI 文本抽取书目。
- dedupe 三级去重（DOI 精确 > 标题归一 > 作者年+标题 Jaccard≥0.9），合并决策落 audit.merges 可复算；字段冲突落 audit.field_conflicts。
- 每条记录带 _sources（多库来源），回填 result.records。

### Step 4 — 关键词扩展 + 相关性裁决 + rubric 排序
```bash
python3 scripts/search_engine.py --expand-keywords /app/work/terms.json > /app/work/queries_expanded.json
python3 scripts/search_engine.py --rank /app/work/scored.json > /app/work/ranked.json
```
- terms.json 由模型填（concept 中英术语 + synonyms），引擎只做同义词 OR 展开与查询式生成（不生成术语本身）。
- 模型对每条记录按 rubric{相关性(0/1/2), 方法匹配(0/1/2), 证据强度(0/1/2)} 打分写 scored[]（scores + notes 每条可解释）；rank 子命令做稳定排序（并列按 record_id 字典序）。
- 回填 result.queries（展开后）、result.ranked_records（rank 顺序 + 每条筛选依据）。

### Step 5 — 覆盖度（分母冻结，绝不反推）
```bash
python3 scripts/search_engine.py --coverage /app/work/refs.json /app/work/hits_log.json > /app/work/coverage.json
```
- refs.json = 冻结的参考集（从材料/贡献的引用图抽出），hits_log.json = 各轮命中记录（query_id/record/query_string/source）。
- 命中判定用 match_pair；未命中按 time_window / record_anomaly / pending_review 等候选缺失类标注（引擎只给候选，模型用查询/来源证据确认）。分母=冻结可用参考计数，绝不从结果集反推；回填 result.coverage，缺类写进 search_report 的遗漏说明。

### Step 5.5 — 增益双跑（0 请求）
```bash
python3 scripts/gain_probe.py --result /app/output/result.json --emit-into
```
正常（引擎去重 + verify 全开）vs 退化（--ablate 关闭机检）真跑两遍 + 五类污染反例（编造记录/缺来源/rank 幽灵/覆盖度分母/短报告）自测 + 真实书目三级去重演示，写 result.gain_evidence。

### Step 6 — 校验收尾
```bash
python3 scripts/verify_check.py --result /app/output/result.json --case /input/case.json \
    --out /app/output/check_report.json --emit-into
```
- 非 0 退出码逐条回填后重跑（直到 PASS 或如实保留问题并降级 status）。
- 回填 search_report（≥100 字，含检索范围/结果集规模/去重/覆盖缺口/已覆盖与未覆盖方向）；status 如实：answered / partial / insufficient_evidence / input_error；verdict 与 run_status.state 一致。

## 输出 schema（result.json 关键块）
```json
{
  "case_id":"…", "status":"…",
  "result": {
    "research_question":"…", "scope":{"databases":[],"year_range":[],"include_types":[]},
    "records": [{"record_id","title","authors","year","doi","venue","source_db","_sources":[]}],
    "dedup": [{"rule","score","merged","into","sources"}],
    "queries": [{"query_id","concept","lang","query","round"}],
    "ranked_records": [{"rank","record_id","total","scores":{"relevance":0,"method":0,"evidence":0},"notes"}],
    "coverage": {"usable_refs","hits","coverage","per_reference":[],"misses":[],"denominator_note":"…"},
    "search_report":"…(≥100字，含遗漏说明)",
    "run_status":{"state":"…","reason":"…"}, "verdict":"…", "verdict_basis":"…"
  },
  "uncertainties":{"missing_metadata":[],"conflicts":[],"not_retrievable":[],"permission":[],"summary":"…"},
  "changelog":[]
}
```

## 校验器会抓的错（verify_check.py + search_engine.py）
1. records 为空=FAIL（须交付可追溯文献结果集，不可只给文字）。
2. 记录无 title/doi（疑似编造）=FAIL；记录缺 source_db/_sources（不可追溯）=FAIL。
3. ranked_records 引用不存在的记录=FAIL。
4. search_report <100 字=FAIL。
5. coverage 分母未声明「冻结/不反推」=FAIL。
6. verdict=delivered 但 state∈{skeleton,error}=FAIL（进度矛盾）。

## 异常处置

| 异常 | 处置 |
|------|------|
| 材料无任何可抽书目 | records 置空 + search_report 说明 + status=insufficient_evidence |
| DOI 缺 / 元数据缺失 | 保留已有字段，missing_metadata 记 uncertainty（不编造补齐） |
| 两库元数据冲突 | 保留双方值，conflicts 记 uncertainty，规则落 dedup.field_conflicts |
| 命中参考集为空 | coverage.coverage=null，denominator_note 说明参考集未提供 |
| 检索结果冲突/矛盾 | 双方记录都保留并标 uncertainty，不擅自屏蔽 |
| 权限/接口异常 | run_status.state=error + reason，verdict 相应降级，不补造文献 |
| 跨语言术语 | expand-keywords 只做对齐表展开；模型提供术语对齐，引擎不生成术语 |

## 最小调用示例（示意，非正式案例结果）
```bash
python3 scripts/search_engine.py --extract-records resources/example-materials.json
python3 scripts/search_engine.py --dedupe resources/example-records.json
python3 scripts/search_engine.py --expand-keywords resources/example-terms.json
python3 scripts/search_engine.py --rank resources/example-scored.json
python3 scripts/search_engine.py --coverage resources/example-refs.json resources/example-hits.json
python3 scripts/verify_check.py --result resources/example-result.json --out /tmp/report.json
```
示意输出节选（完整见 resources/example-result.json，**仅说明接口**）：
- record：`{record_id:"R01", title:"CRISPR screens in T cells", year:2020, doi:"10.1000/xyz.1", source_db:"EuropePMC", _sources:["EuropePMC"]}`
- dedup：`{rule:"doi_exact", score:1.0, merged:"…", into:"…", sources:["Crossref","EuropePMC"]}`
- coverage：`{usable_refs:9, hits:7, coverage:0.7778, denominator_note:"分母=冻结可用参考计数，绝不从结果集反推"}`

## 已知限制
- 只做检索/筛选/排序/追踪，不做单篇精读、全文解析、写作润色或资料库整理。
- 覆盖度分母依赖冻结参考集；参考集缺失时 coverage=null 并如实声明，不虚构覆盖。
- 相关性与纳排理由由模型裁决，属语义判断，存在误判风险；确定性引擎只保证书目/去重/排序/覆盖可复算。
- 跨语言术语对齐表由模型提供；引擎不自动发现同义词（避免幻觉）。