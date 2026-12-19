# SUBMISSION — Nanopublication：科研阅读，回答问题也给出依据（nanopub-assertion-extractor / v3）

## 好任务：解决什么真实问题，为什么值得做

科研阅读的核心困难不是「读不到」，而是**读完之后结论无法复核**：一段结论常被整段塞进一个「断言」字段，
证据找不到逐字片段、找不到页码段落，强度被无意抬高（把 `may inhibit` 写成 `inhibit`，把 `associated with` 写成 `causes`），
下游程序拿到的结构字段残缺、彼此不自洽，别人想回原文核对时只能靠猜。纳米出版物（nanopublication）本来就是为了解决这件事：
把一条科学结论做成带四命名图（head / assertion / provenance / pubinfo）的最小可验证知识单元，每条结论都能回到原文某一页某一段的逐字证据。

本题固定在真实论文上考察四个问题——**拆得细**（一段结论拆成若干条各自可判断真假的断言）、**对得上**（每条断言绑定最小充分证据与原文位置）、
**追得回**（断言→证据→论文/作者/年份的链路完整）、**读得懂**（导出结构符合约定字段与序列化形态，下游可直接解析）。
值得做的原因很直接：这是科研综述、证据综合、机器可读知识库的共同底座，而基础 Agent 在这个任务上最容易犯的恰恰是
（a）整段摘要当一条断言、（b）改写原文当证据、（c）强度/因果升格、（d）定位编造、（e）字段缺失或前后矛盾，且没有自检机制。

## 好作品：方案或 Skill 怎么用，关键流程、输入输出与适用条件

**Skill**：`nanopub-assertion-extractor`（v3）。`SKILL.md` + 6 个纯标准库脚本 + 7 篇参考规范 + 1 组虚构教学样例（标明示意）。
设计取向一句话：**语义判断全部交还模型，确定性机械工作全部下沉为脚本**（v2 的错误正是用正则替代语义判断导致质量退化）。

**流程（S0–S6，仅 S1 消耗模型请求，脚本均 0 请求、退出码恒 0）**
1. `np_skeleton.py`（S0，先落骨架）：递归扫描 `/input/case.json`、`task.md` 与全部文本材料（json/md/txt/xml/html/csv，兼 `/app/work/pdf_text.txt`），
   归一为 `/app/work/source.json`（`papers[]` 元数据 + `paragraphs[]` 带稳定 `pid`/`paragraph_id`/`page`/`section`/`text`；根级题录只归第一来源）；
   并按 `output_contract` 生成含 `case_id` 与全部契约字段的 `/app/output/result.json` 骨架——此后 result.json 恒存在可解析。
2. **模型语义抽取**（S1，唯一模型步骤）：读 `source.json` 原文，按 `references/assertion-extraction-spec.md` 拆出单一、可判断真假的断言，
   逐条给出 `statement / subject / predicate(受控词表) / object / qualifiers / kinds / assertion_strength / hedging_markers /
   evidence_quote(逐字) / evidence_location(paragraph+page+page_basis) / evidence_type / inference_note / confidence_basis /
   support / source_id / drop_reason`，并写 `relation_map`（措辞→受控谓词理由），整体写入 `/app/work/assertions.json`。
3. `np_export.py`（S2）：仅导出有逐字证据且非 unsupported 的断言，每条生成四命名图 nanopublication（head 以 np 本体 URI 命名 +
   `#assertion`（三元组 + 原文标签 + qualifiers）+ `#provenance`（prov:wasDerivedFrom + 证据引文/定位/页码依据/强度/hedging/证据类型/置信度依据/来源）+ `#pubinfo`（生成者/时间/许可/主题）），
   附来源题录图；同步生成 `assertion-source-table.md` 对照表（主表 + 未导出附表），回填 `result.assertions/evidence/statistics/outputs/nanopublications`，
   并把不可导出断言自动登记 `uncertainties`。
4. `validate_np.py`：独立 TriG 结构校验（花括号配平、四图齐全非空、head 三属性、provenance 七要素、pubinfo 三要素、谓词非字面量）。
5. `np_audit.py`（S3）：C1–C16 机械复核——契约字段与 case_id；断言非空；12 必备字段；support/verification 与原因；
   **证据逐字回证**（支持 `[...]` 省略，优先按定位段落，其次来源段落池，报 `quote_not_at_locator` / `quote_not_verbatim`）；
   **定位可回指**（段落序号/paragraph_id 存在、有 page 必须有 page_basis）；**hedging 一致**（含 hedging 词不得标 definitive；
   `causes` 不得来自相关性措辞或 suggestive/correlational）；**粒度**（分号/多句/长转折→compound_blob）；受控谓词；置信度依据；
   id 唯一与 source_id 存在；TriG 结构；**TriG↔result 一致**（数量、id 集合、谓词、unsupported 不泄漏）；对照表；uncertainties 登记与 status 诚实；statistics 一致。
   FAIL 时 `problems` 形如 `C5:quote_not_verbatim_NP003`，按编号逐条修 `assertions.json` 后重跑。
6. `gain_probe.py`（S5）：对真实 result 做机制消融（正常 vs `--ablate all`）+ 内置合成基线注入 **22 类污染** + 3 项边界。
7. `finalize.py`：一条命令串起 export → validate → audit → gain_probe（异常不中断、恒退出 0），打印 `{"ok", "validator_verdict", "problems"}`。

**输入**：`/input/case.json`（case_id、output_contract，可能内嵌段落）、`/input/task.md`、`/input` 下材料文本（PDF 需先由平台文本工具导出 `/app/work/pdf_text.txt`）。
**输出**：`/app/output/result.json`（case_id + output_contract 全字段 + result.assertions/statistics/outputs/validator/gain_evidence + uncertainties + validator_verdict + change_record）、`nanopubs.trig`、`assertion-source-table.md`。
**适用条件**：有可读文本的科研论文/摘要/多来源材料；纯 Python 3 标准库、无网络依赖；纳米出版物 URI 为离线占位（`https://w3id.org/np/LOCAL/...`），未签名未注册，不伪造正式 `purl.org/np/` 标识。

## 好效果：有无对比与可核验证据

**1) v1 → v2 → v3 的真实缺陷与修正（可复核）**
- v2（42.0）把断言拆分/强度分级/证据定位交回正则与词重叠，在 harbor 重放时语义质量不可控；v3 把 S1 交还模型（读原文拆句、判强度、写逐字引文），保留 v2 的脚本可靠性。
- v2 的 `verify_check.py` 仅 8 项且不核 TriG↔result 一致性、不核谓词受控、不核 TriG id 集合与谓词映射；v3 的 `np_audit.py` 扩到 **C1–C16** 并在实测中修出两类真缺陷：
  TriG 图名解析未去尖括号导致四图误报（已修 validate_np 与 np_audit 两处）；污染自测首轮 16/22 → 补 C7 因果升格判据、补 C13 id 集合/谓词比对并修正 3 处注入构造 → **22/22**。
- v2 的 `nanopublications` 字段只是断言数组复制、`uncertainties` 不登记 unsupported；v3 导出真实 nanopublication 描述符（URI/三图/主谓宾/强度/来源），并自动把不可导出断言登记进 `uncertainties`（去重、保留既有条目）。
- v1（69.0）无任何脚本、无法自检；v3 每条断言都有 16 项机检背书，失败可定位到检查编号与断言 id。

**2) 校验层增益（`gain_probe.py` 真跑）**
- 合成基线（3 条断言：1 supported 数值断言 + 1 suggestive 断言 + 1 unsupported 待登记）导出后：干净基线 **PASS 16/16**，两次运行 problems 完全一致（确定性）；
- **22 类污染注入**（丢 case_id、丢契约字段、空断言、缺主体、缺引文、假引文、缺定位、有页码无依据、hedge 降级、因果升格、复合句、失控谓词、缺置信度依据、重复 id、未知来源、TriG 缺失、head 损坏、对照表缺失、unsupported 未登记、unsupported 引文泄漏、统计不一致、过度声明）：
  **正常模式 22/22 命中且命中预期检查项，退化模式（--ablate all）0/22 命中**；
- 边界 3/3：干净基线 PASS、两次运行一致、空输入诚实 FAIL 且不崩溃；
- 实测真实交付链（虚构 mini-case，7 条断言，含 definitive/suggestive/correlational/conditional 与 inhibits/associatedWith/rel_no_effect/rel_tolerated/rel_mediates 及 1 条 unsupported）：
  `np_skeleton` 落骨架 8 段 → `finalize` **ok=true / PASS / problems=[]** → 6 条 nanopub 导出、1 条 unsupported 登记 `uncertainties` → `gain_probe` 22/22 抓到、退化 0/22、边界 3/3；
  非法 `case.json` 时骨架仍写出（case_id=unknown）、finalize 不崩溃且 verdict=FAIL，退出码恒 0。
- 声明边界：以上是**校验层开/关的机制消融与污染反例对照**，不等于平台「基础 Agent vs 参赛 Skill」白板对照；平台对照由平台生成，本包不冒充、不预置正式案例答案。

**3) 为何相对基础 Agent 更可信**：基础 Agent 容易把整段摘要写成一条断言、改写原文当引文、把 `may`/`associated with` 升格为 definitive/causes、给不出可回指的段落定位并漏填字段；
本 Skill 用「source.json 稳定段落索引 → 模型逐条语义抽取 → 逐字回证 → hedging/因果/粒度/受控谓词机检 → 四图 TriG 与 result 一致性检查 → 22 类污染自测」把这些错误变成可自动拦截的硬约束，
问题清单可定位到编号与断言 id，一轮 `finalize` 即可复核，且除 S1 外全程 0 模型请求、纯标准库、离线可复跑。
