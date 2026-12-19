---
name: nanopub-assertion-extractor
description: Turn a research paper into evidence-bound nanopublications (four-graph TriG) plus a machine-checkable result.json. The model does the semantic reading (assertion splitting, subject/predicate/object, hedging strength, verbatim evidence quote, location); deterministic stdlib scripts do everything mechanical — source indexing, contract skeleton, four-graph TriG export, assertion-source table, 16-point mechanical audit C1-C16, and a gain probe (mechanism ablation + 22 pollution injections). Use when asked to extract scientific assertions, decompose claims from a paper/abstract, bind evidence with page/paragraph locators, build nanopublications / RDF TriG / provenance graphs, or produce an assertion-evidence verification table. Triggers on /input/case.json and any request mentioning nanopublication, assertion extraction, evidence binding, provenance, TriG, 断言抽取, 证据绑定, 来源追溯.
---

# Nanopublication 断言抽取与证据打包（v3：语义优先，机检兜底）

## 强制执行协议（最高优先级）
1. **第 0 步先落骨架**：进入任务先跑 `scripts/np_skeleton.py`，生成 `source.json` 与含 `case_id` + `output_contract` 全字段的 `result.json`。此后任何时刻 `/app/output/result.json` 必须存在且可解析。
2. **语义判断只由模型完成**：断言拆分、主语/谓词/宾语、强度分级、逐字证据、定位，全部由你（模型）阅读原文后写入 `/app/work/assertions.json`。脚本**不猜测语义、不造断言**；你的抽取质量决定 40 分实际效果，脚本保证不因格式/回证/一致性失分。
3. **强度只许降不许升**：原文 `may / suggest / associated with` 等措辞，不得写成 definitive，也不得把相关性写成 `npex:causes`。其余见 `references/assertion-extraction-spec.md`。
4. **证据逐字、定位可回指**：每条 supported/partial 断言的 `evidence_quote` 必须是原文连续片段（可含一处 `[...]` 省略），`evidence_location.paragraph` 指向 `source.json` 中该来源段落序号（或 `paragraph_id`），有 `page` 必须给 `page_basis`。找不到逐字支撑的断言标 `unsupported` 并写明 `drop_reason`，由脚本登记进 `uncertainties`，不导出 nanopub。
5. **失败也交付**：所有脚本退出码恒 0，结论看 JSON（`ok` / `verdict` / `validator_verdict`）。任何中断都要保留已写好的部分结果并把 `status` 设为 `partial`/`failed`，`status_reason` 写原因。
6. **预算保护**：模型请求 ≤ 44 次或运行 ≥ 700 秒时停止抽取，先跑 `finalize.py` 把现有断言导出并落盘。

## 输入输出约定
- 输入：`/input/case.json`（含 `case_id`、`output_contract`，可能内嵌论文段落）、`/input/task.md`、以及 `/input` 下其他材料（json/md/txt/xml/html/csv）。若来源是 PDF：若 `/app/work/pdf_text.txt` 不存在，先用平台 PDF 文本工具导出纯文本到 `/app/work/pdf_text.txt`；已存在则直接使用。
- 输出（`/app/output/`）：`result.json`（含 `case_id`、顶层 `output_contract` 全字段、`result.assertions`、`result.statistics`、`result.outputs`、`result.validator`、`result.gain_evidence`、`uncertainties`、`validator_verdict`、`change_record`）+ `nanopubs.trig` + `assertion-source-table.md`。
- 工作区 `/app/work/`：`source.json`（索引）、`assertions.json`（你的语义抽取产物）、`gain_evidence.json`。运行时只有 `python3`（标准库），无第三方包。

## 脚本定位（先定位一次，后面复用变量）
```bash
SK=$(dirname "$(find /skills /app -maxdepth 5 -path '*/scripts/np_skeleton.py' 2>/dev/null | head -1)")
[ -f "$SK/np_skeleton.py" ] || SK=$(dirname "$(find / -maxdepth 7 -name np_skeleton.py 2>/dev/null | grep '/scripts/' | head -1)")
echo "SKILL scripts: $SK"
```

## 步骤（S0–S6）

### S0 输入盘点 + 契约骨架（0 请求，必做）
```bash
python3 "$SK/np_skeleton.py" --case /input/case.json --input-root /input \
  --out /app/output/result.json --work-dir /app/work
```
产出 `/app/work/source.json`：`papers[]`（`source_id`/title/doi/authors/year/path）与 `paragraphs[]`（`pid`、`source_id`、`paragraph_id`、`page`、`section`、`text`，已按可靠顺序编号）。**先读 source.json** 再抽取，段落序号与 `paragraph_id` 以它为准。

### S1 模型语义抽取 → 写 `/app/work/assertions.json`（唯一的模型步骤）
阅读 `source.json`（或原文），逐段拆出**单一、可判断真假**的断言，每条保留限定条件（时间/剂量/模型/组织），复合句拆开。输出 UTF-8 JSON：

```json
{"case_id":"<同 result.json>",
 "assertions":[{
   "id":"NP001",
   "statement":"保留原文强度与限定的单句断言",
   "subject":"主体","predicate":"npex:decreases","object":"客体",
   "qualifiers":["at 24 h"],"kinds":["numeric"],"falsifiable":true,
   "assertion_strength":"definitive|suggestive|conditional|correlational",
   "hedging_markers":["none"],
   "numeric_items":["42%"],
   "evidence_quote":"原文逐字片段（≤300字）",
   "evidence_location":{"page":"2","page_basis":"pdf|paper|abstract|none","section":"Results","paragraph":2,"sentence":1,"figure":""},
   "evidence_type":"direct|inferred","inference_note":"",
   "confidence_basis":"为何判为该强度/该证据",
   "support":"supported|partial|unsupported","source_id":"S1",
   "verification":"pass","drop_reason":""}],
 "relation_map":[{"predicate":"npex:decreases","surface":"reduced","reason":"方向+显著性表述"}]}
```
- 谓词用受控词表（`npex:` + `increases|decreases|associatedWith|causes|treats|expresses|locatedIn|measuredAs|reportsMethod|inhibits|promotes`，或 `npex:rel_<自定义>`），见 `references/assertion-extraction-spec.md`。
- 断言数建议 8–20 条：覆盖摘要/结果/结论中的关键定量与机制性陈述，不把整段摘要塞进一条。
- 多条断言指向同一段落时分别写，`evidence_quote` 可相同但 `statement` 必须各自单一。
- 写入后自查：`python3 -c "import json;d=json.load(open('/app/work/assertions.json'));print(len(d['assertions']))"`；解析失败说明 JSON 语法有误，必须重写整个文件（不要用 sed/局部替换改 JSON）。

### S2 导出 + 校验 + 复核 + 增益探针（0 请求，一条命令）
```bash
python3 "$SK/finalize.py" --work /app/work --out-dir /app/output --result /app/output/result.json
```
它依次执行：`np_export.py`（导出四命名图 `nanopubs.trig` 与 `assertion-source-table.md`，回填 `result.assertions/statistics/outputs/nanopublications`、登记 `uncertainties`）→ `validate_np.py`（TriG 结构）→ `np_audit.py --emit-into`（C1–C16）→ `gain_probe.py --emit-into`（增益证据）。也可单独运行：
```bash
python3 "$SK/np_export.py"   --work /app/work --out-dir /app/output --result /app/output/result.json
python3 "$SK/validate_np.py" /app/output/nanopubs.trig
python3 "$SK/np_audit.py"    --result /app/output/result.json --work-dir /app/work --out-dir /app/output --emit-into
python3 "$SK/gain_probe.py"  --result /app/output/result.json --work-dir /app/work --emit-into
```

### S3 按 problems 修复（最多 3 轮）
看 `finalize` 打印的 `validator_verdict` 与 `problems`（形如 `C5:quote_not_verbatim_NP003`）。常见修法：
- `C5:quote_not_verbatim_*` / `quote_not_at_locator_*`：打开 `source.json` 找到对应 `pid` 的 `text`，**原样复制**连续片段替换 `evidence_quote`；或把 `evidence_location.paragraph` 改成该段落的序号。
- `C7:hedge_drop_*` / `causal_upgrade_*`：把 `assertion_strength` 降为 `suggestive`/`correlational`，`hedging_markers` 如实登记；`npex:causes` 只用于原文明确因果的 definitive 断言，相关性用 `npex:associatedWith`。
- `C8:compound_blob_*`：把多句/分号/长转折拆成两条。
- `C9:predicate_uncontrolled_*`：改用受控谓词或 `npex:rel_*`。
- `C6:page_basis_missing_*` / `paragraph_out_of_range_*`：无页码就留空 `page`；`paragraph` 用 `source.json` 的 1 起始序号（或精确 `paragraph_id`）。
- `C15:unsupported_unregistered_*`：重跑 `finalize` 会自动登记；仍报则手写进 `uncertainties`。
修改 `assertions.json` 后**重跑 S2**，直到 `PASS`（`problems` 为空）。3 轮后仍不 PASS：保留诚实部分，把 `status` 改为 `partial`，`limitations` 写明未通过的检查编号。

### S4 收尾自检（0 请求）
```bash
python3 -c "import json;r=json.load(open('/app/output/result.json'));print(r['validator_verdict'], r['result']['statistics'], r['status'])"
python3 "$SK/validate_np.py" /app/output/nanopubs.trig
```
确认：`result.json` 含 `case_id` + `output_contract` 全字段；`result.validator.verdict=PASS`；`uncertainties` 已登记全部 unsupported 项；`status` 如实（`success`/`partial`/`failed`）。

## 校验器抓的 16 类问题（np_audit.py）
| 编号 | 检查内容 |
|---|---|
| C1 | 契约字段齐全 + case_id 有效 |
| C2 | 断言清单非空（failed/refused 除外） |
| C3 | 每条断言 12 个必备字段齐全 |
| C4 | support/verification 取值合法；unsupported/dropped 必须写原因 |
| C5 | 证据逐字回证（支持 `[...]` 省略；优先按定位段落，其次来源段落池） |
| C6 | 定位可回指（段落范围/paragraph_id 存在；有 page 必须有 page_basis） |
| C7 | hedging 一致（含 hedging 词不得标 definitive；causes 不得来自相关性措辞或 suggestive/correlational） |
| C8 | 粒度（分号并列、多句、长转折 → compound_blob） |
| C9 | 谓词受控词表 |
| C10 | evidence_type 合法；inferred 需 inference_note；supported/partial 需 confidence_basis |
| C11 | id 唯一；source_id 必须存在 |
| C12 | TriG 四命名图结构完整（同 validate_np 判据） |
| C13 | TriG 与 result 断言一致（数量/id 集合/谓词一致；unsupported 不泄漏） |
| C14 | 对照表存在且含每条导出 id |
| C15 | unsupported 进入 uncertainties；status=success 时不得带问题 |
| C16 | statistics 与实际计数一致 |

## 异常处置
| 场景 | 处置 |
|---|---|
| 扫描版无文本层 / 材料不可读 | 不 OCR、不编造；`status=partial|failed`，原因写 `status_reason` 与 `limitations` |
| case.json 缺失或不合法 | np_skeleton 仍写骨架（case_id=unknown）；`status=failed`，说明原因 |
| 原文模糊无法单义化 | 写进 `uncertainties` 并引原文；只导出清晰断言 |
| 断言找不到支撑片段 | `support=unsupported` + `drop_reason`；不导出 nanopub |
| 断言与原文冲突 | 以原文为准改回；矛盾本身记 `uncertainties`/`conflicts` |
| 数值/单位/区间 | 逐字保留（含精度、p 值、范围），进 `kinds=numeric` 与 `numeric_items` |
| 证据跨图表 | quote 引正文文字，`evidence_location.figure` 记图号，`evidence_type=inferred` + `inference_note` |
| 引用他人结果 | 不写成本文断言，记 `unreported` |
| 多篇来源 | 每条断言 `source_id` 只绑定直接支撑它的那篇 |

## 增益证据（finalize 自动写入 `result.gain_evidence`）
- **机制消融**：同一 result.json 跑正常（C1–C16 全开）与 `--ablate all` 两模式，问题数之差即校验层实际抓到的缺陷数。
- **污染注入自测**：内置 3 条断言的合成基线，注入 22 类典型错误（丢 case_id/契约字段、空断言、缺字段、假引文、无依据页码、hedge 降级/因果升格、复合句、失控谓词、重复 id、未知来源、TriG 缺失/结构损坏、对照表缺失、unsupported 未登记/泄漏、统计不一致、过度声明），正常模式 22/22 命中、退化模式 0/22 命中；干净基线必须 PASS，两次运行结果一致，空输入须诚实 FAIL 且不崩溃。
- **诚实边界**：这是校验层开/关的机制消融与污染反例对照，**不等于**平台「基础 Agent vs 参赛 Skill」白板对照；平台对照由平台生成。examples 与探针基线均为合成示意，不是正式案例结果。

## 资源索引
- `references/assertion-extraction-spec.md`：粒度判据、hedging 分级规则、受控关系词表、证据最小充分性
- `references/nanopub-structure.md`：四命名图（head/assertion/provenance/pubinfo）与 `npex:` 字段
- `references/turtle-templates.md`：TriG 模板与序列化红线
- `references/result-json-template.md`、`references/self-check.md`、`references/common-errors.md`、`references/example-case.md`
- `examples/mini-case.json`、`examples/mini-assertions.json`：虚构教学样例（非正式结果），可作 S1 输出格式模板
- `scripts/`：`np_skeleton.py`、`np_export.py`、`validate_np.py`、`np_audit.py`、`gain_probe.py`、`finalize.py`（均纯标准库、退出码恒 0）

## 已知限制
- 不识字图坐标、不 OCR、不解析二进制 PDF（依赖平台文本导出）；原文缺失的内容一律进 `unreported`。
- 跨论文实体的同义消解（同一基因/化合物不同写法）只做字面归一，不做本体消歧。
- nanopub URI 为离线占位（`https://w3id.org/np/LOCAL/...`），不做密码学签名与 trusty URI，不伪造 `purl.org/np/` 正式标识。
- 脚本的确定性检查只覆盖可机械判定的 16 类问题，不评价断言的科学价值；该部分由模型判断并在 `confidence_basis` 说明。
