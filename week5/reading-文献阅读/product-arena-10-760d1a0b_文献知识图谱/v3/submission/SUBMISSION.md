# SUBMISSION — 阅读15｜文献知识图谱构建（lit-kg-builder / v3）

## 好任务：解决什么真实问题，为什么值得做

科研人员面对的不是一篇论文，而是**一组互相引用、条件各异、结论可能打架的论文**。要做的判断是：这篇里的「方法 X」和那篇里的「方法 X」是不是同一个东西？「A 优于 B」是在什么条件下说的，换一篇还成立吗？「不优于」这种否定结论有没有被抽成正向边？结论能不能回到原文某一段的逐字证据去核对？
这恰恰是文献知识图谱（entities + relations + evidence）要解决的事，也是基础 Agent 最容易翻车的地方：**跨篇同名默认合并**（把两篇不同物理样品/不同数据集版本合成一个节点，把两条矛盾结论压成一条）、**把否定句抽成肯定边**、**条件丢失**、**引文被改写或段落定位编造（甚至自造 PDF 页码）**、**把共现当关系建边**、**导出 CSV/JSON/报告彼此对不上**、**查询只是嘴上说说没有真的在图上跑**。

本题（阅读15，输入已修订为两篇独立论文 + `corpus-manifest.json`）考察五个问题：**抽得准**（实体真实出现、类型合规、带逐字证据）、**连得对**（受控谓词、方向正确、否定/推测/条件用 stance 而非反向）、**对得齐**（跨篇同名必须显式决策：合并要逐字依据，不合并要登记冲突；每条边只属一篇）、**查得到**（≥3 个查询在图上真实执行、计数可复算、附证据）、**交得出**（`nodes.csv`/`edges.csv`/`kg.json`/`kg_report.md`/`queries.md` 与 `result.json` 同源一致、契约字段齐全、无 PDF 页码自造）。
值得做的原因很直接：证据综合、系统综述、机器可读知识库、领域图谱构建都以此为底座；而这类任务「看起来简单、一核就露馅」，正适合做成带机检闭环的 Skill。

## 好作品：方案或 Skill 怎么用，关键流程、输入输出与适用条件

**Skill**：`lit-kg-builder`（v3）。`SKILL.md` + 6 个纯标准库脚本 + 4 篇参考规范 + 1 组虚构教学样例（标明示意）。
设计取向一句话：**语义判断全部交还模型（读原文判断谁是实体、什么关系、什么方向、什么强度、跨篇是否同指），确定性机械工作全部下沉为脚本**（索引、骨架、编号、解析、导出、查询执行、16 项机检、增益探针）。v2 的失分正是用「通用正则打底」替模型做了语义判断——真实论文上正则命中率不可控，重放时质量塌方。

**流程（S0–S4，仅 S1 消耗模型请求，脚本均 0 请求、退出码恒 0）**
1. `kg_skeleton.py`（S0，先落骨架）：递归解析 `/input/case.json`、`corpus-manifest.json`、`primary-material.json`、`secondary-material.json`、`material.json`（json/xml/md/txt 都归一为段落），
   产出 `/app/work/corpus.json`（`sources[]`：source_id/role/title/doi/authors/year/license，**根级题录只归第一篇**；`paragraphs[]`：`pid`、`source_id`、**组织方 JATS `paragraph_id`**、缺则 `seg-###`、`section`、`text`）与 `/app/work/ledger.json`，
   并按 `output_contract` 生成含 `case_id` + 全部契约字段的 `/app/output/result.json` 骨架（`status=partial`、`limitations` 预写「无 PDF 页码、公式线性化」），此后 result.json 恒存在可解析。
2. **模型语义抽取**（S1，唯一模型步骤）：读 `corpus.json` 原文，按 `references/types.md`（10 类实体、11 个受控谓词及方向规则）、`references/triple-spec.md`（schema + 建边禁忌）、`references/normalization.md`（篇内合并 / 跨篇合并门槛 / 冲突处置）写出 `/app/work/kg.json`：
   `entities[]`（mention/normalized_name/type/aliases/source_id/evidence[{paragraph_id,quote}]/attribution/note）、`triples[]`（subject/object 引用 entity_id、predicate、condition、stance、confidence、evidence、attribution、note）、`merges[]`（canonical_id/members/decision/basis，merged 需逐字 evidence）、`conflicts[]`（name/type/sources/basis/evidence）、可选 `queries[]`（6 种类型）。
3. `kg_export.py`（S2）：**不猜语义**，只做确定性整理——补 `<source_id>-E##`/`-T###`/`M##`/`CF##` 编号；把字符串或 `{name}` 形式的主语/宾语在同来源实体表内按 normalized_name/mention/aliases 机械解析为 entity_id（同来源优先）；导出 `nodes.csv`、`edges.csv`、`kg.json`、`kg_report.md`；回填 `result.entities/triples/merges/conflicts/sources/statistics/outputs`、扁平 `evidence`（node/edge 绑定）、顶层 `conflicts`，并按字段名语义回填 `output_contract` 声明字段。
4. `kg_query.py`（S3）：读 `work/queries.json` 或 `kg.json` 内 `queries[]`，不足 3 个时按图确定性补足（度数最高实体的 neighbor、最常见谓词的 predicate、跨篇同名 cross_paper、否定/低置信 negation），在**已导出图谱上真实执行** 6 类查询（neighbor/predicate/cross_paper/negation/conflict/entity_lookup），每条输出 `result{count,nodes,edges,items}`、`evidence[]`（source_id+paragraph_id+quote）、`unresolved[]`、`note`；写 `queries.json`/`queries.md` 并回填 `result.queries`。
5. `kg_audit.py`（S4）：**C1–C16** 机械复核（详见 `SKILL.md` 表）——契约字段与 case_id、实体/三元组非空、实体 9 字段与类型体系/other 需 note/短引 ≤200、三元组 11 字段与枚举/幽灵实体/direction、**证据逐字回证**（支持 `[...]` 省略；报 `quote_not_at_locator` / `quote_not_verbatim`）、**定位合规**（paragraph_id 必须存在；禁止 page 字段与「page N/第N页」自造页码）、**跨篇不融合**（边证据来源 = 两端实体来源；禁一条边挂多来源）、**跨篇同名必须登记 merges/conflicts**（merged 需逐字依据；not_merged 需对应 conflict）、**mention 落地**、受控谓词与 related_to 理由、id 唯一与 source_id 存在、**查询 ≥3 且计数在图上重算**、**CSV 行数/ kg.json 计数/报告 id 覆盖 / outputs 计数**、**证据绑定条数**、uncertainties 集合与 status 诚实（`status_overclaim`）、**statistics 11 项逐一相等**。FAIL 时 `problems` 形如 `C5:quote_not_verbatim@P1-T001`，按编号改 `kg.json` 后重跑。
6. `gain_probe.py`（S5）：对真实 result 做机制消融（正常 vs `--ablate all`）+ 内置合成双论文基线注入 **36 类污染** + 3 项边界。
7. `finalize.py`：一条命令串起 export → query → audit → gain_probe（异常不中断、恒退出 0），打印 `{"ok", "validator_verdict", "problems"}`。

**输入**：`/input/case.json`（case_id、output_contract）、`/input/corpus-manifest.json`、`/input/primary-material.json`、`/input/secondary-material.json`、`/input/material.json`、`task.md`。
**输出**：`/app/output/result.json`（case_id + output_contract 全字段 + result.{sources,n_paragraphs,entities,triples,merges,conflicts,queries,statistics,outputs,validator,gain_evidence} + evidence + validator_verdict + change_record）、`nodes.csv`、`edges.csv`、`kg.json`、`kg_report.md`、`queries.json`、`queries.md`。
**适用条件**：有可读文本的论文语料（单篇也可退化为单来源）；纯 Python 3 标准库、无网络；定位只用组织方段落 ID，**没有也不编造 PDF 页码**。

## 好效果：有无对比与可核验证据

**1) v1 → v2 → v3 的真实缺陷与修正（可复核）**
- v1：方法论齐全但**零脚本**，图谱无法被 Harbor 重放机械复核，只能靠模型逐条照做。
- v2（64.0）：补了 5 个脚本，但 `kg_extract.py` 用**通用正则 `GENERIC_PATTERNS` 打底**替模型抽实体/关系，脚本承担了语义判断；`verify_check.py` 只有 6 项（契约/类型/幽灵/回证/id/查询/CSV），**不核跨篇同名登记、不核 merge 依据、不核 mention 落地、不核受控谓词、不核查询计数、不核 kg.json↔result 计数、不核证据绑定、不核 statistics、不禁 PDF 页码**。
- v3：把语义抽取**完全交还模型**（S1 写 `kg.json`，脚本零抽取逻辑、零正则打底）；机检扩到 **C1–C16**；适配输入修订（primary+secondary 双篇 + manifest，根题录只归第一篇，JATS `paragraph_id` 优先，缺失给 `seg-###`）；新增 `finalize.py` 一键串跑。
- v3 实测修出的真缺陷：`kg_export.resolve_entity` 对 `{entity_id}` 引用返回空实体导致 `queries.md` 出现空主语（已改为按 entity_id 回查实体返回 `(rid, ent)`）；`kg_audit` 一处 `add("7" and "C7", ...)` 笔误（已改）；`kg_query` 只读 `work/queries.json` 不读 `kg.json` 内 `queries[]` 导致样例自带 4 条查询被自动补足覆盖（已补读取，实测恢复 Q1–Q4 全部非自动）。

**2) 校验层增益（`gain_probe.py` 真跑）**
- 合成双论文基线（P1 4 段 / P2 4 段；9 实体、5 边含 speculative improves、3 条 not_merged 合并、3 条冲突、4 条查询）导出后：干净基线 **PASS 16/16**，两次运行 problems 完全一致（确定性）；
- **36 类污染注入**（丢 case_id、丢契约字段、空实体、空三元组、实体缺引文/缺段落/假引文/引错段、非法类型、自造页码、mention 不在段落、边假引文/引错段/缺引文、方向反了、幽灵实体、失控谓词、非法 stance、跨源端点、多源融合、重复 entity_id、重复 triple_id、未知 source_id、跨篇同名未登记、merge 无依据、merged 无证据、not_merged 未登记冲突、查询<3、查询未执行、查询计数不符、nodes.csv 缺失、kg_report.md 缺失、统计不一致、证据绑定不符、冲突登记不符、过度声明）：
  **正常模式 36/36 命中且命中预期检查项，退化模式（`--ablate all`）0/36 命中**；
- 边界 3/3：干净基线 PASS、两次运行一致、空输入诚实 FAIL 且不崩溃；
- 实测真实交付链（虚构 mini-case `mini-kg-demo-001`，2 篇 9 段，9 实体/6 边/3 合并/3 冲突/4 查询）：
  `kg_skeleton` 落骨架 2 源 9 段（题录分篇正确：P1 Demo Author A / P2 Demo Author B,C，DOI 分属 `10.0000/mini.kg.p1`/`.p2`）→ `finalize` **ok=true / PASS / problems=[]** → `kg_query` 4/4 执行（Q1=3、Q2=2、Q3=1、Q4=2）→ `gain_probe` 36/36 抓到、退化 0/36、边界 3/3；
  非法 `case.json` → 骨架 `case_id=unknown`、finalize 不崩溃 `verdict=FAIL`、退出码恒 0。
- 声明边界：以上是**校验层开/关的机制消融与污染反例对照**，不等于平台「基础 Agent vs 参赛 Skill」白板对照；平台对照由平台生成，本包不冒充、不预置正式案例答案。

**3) 为何相对基础 Agent 更可信**：基础 Agent 在文献图谱上典型失败是跨篇同名直接合并、把「不优于」抽成 outperforms、丢条件、改写引文、自造页码、共现建边、导出物彼此不一致、查询不落地；
本 Skill 用「corpus.json 稳定段落索引 → 模型逐条语义抽取 → 逐字回证与定位合规 → 跨篇不融合/同名登记/merge 依据 → 受控谓词与 stance → 查询图上重算 → CSV/JSON/报告/statistics 一致性 → 36 类污染自测」把这些错误变成可自动拦截的硬约束，问题清单可定位到检查编号与实体/边 id，一轮 `finalize` 即可复核，且除 S1 外全程 0 模型请求、纯标准库、离线可复跑。
