# SUBMISSION — Reading 03 · Research Paper Translation（academic-paper-translate v2）

## 一、好任务：把四问与五方向做成可复核的流水线

题面要「把真实文献翻译成可用的双语对照结果」，重点四个问题（术语稳 / 段落全 / 关系准 / 可核验），五方向（术语一致性、长文分段翻译、双语对照、译文核验、结果复核与复用），并强调「关键结论回到原文证据、未报告与不确定明确说明」。本包逐条对应：

| 题面要求 | 本包落点 | 可核验证据 |
|---|---|---|
| 术语稳：术语表真正被执行 | `glossary_tool candidates` 抽候选（缩写/首字母大写短语/高频 n-gram）→ `lock` 体检（冲突、空译名、变体含译名报错）→ `audit` 注入「term_en => term_zh [禁用: variant]」→ verify **C5** 逐单元复算 locked 术语与禁用变体 | 合成 2 页 PDF：4 条 locked 术语 11 处出现全部执行、0 变体；gain_probe 把 locked 译名换成禁用变体 → 正常模式 FAIL(C5)、退化模式漏检 |
| 段落全：跨页跨栏不漏不重不错位 | `segment_units`：逐页 `/Contents` + ToUnicode、页眉页脚带剔除、双栏重排、P/F/T/E/R 编号、定位 `p<页>c<栏>p<序>`、跨页未完结段合并；verify **C3/C4** 段号序列与 SRC 逐字比对 | 27 单元：title 1 / section 6 / paragraph 14 / caption 3 / equation 1 / reference 2；hf_removed=4；删除任一段 → C3 FAIL |
| 关系准：指代、否定限定、数字单位、公式与文献编号 | `protect` 掩码引用 `[n]`、交叉引用 `Fig./Table/Eq./Section N`、数字+单位；`restore` 回填；equation/reference 原样保留；verify **C7/C8/C9/C10/C11** 复算占位符、数字、引用、否定/限定词、标记登记 | 数字 30/30 保留、引用 2/2 保留、占位符回填 3/3；边界用例：否定丢失 → C10 FAIL，否定保留 → PASS |
| 可核验：每段指回原文并说明依据 | `bilingual.md` 每单元带 `unit_id \| location \| kind` + SRC/TGT/NOTE；`result.json` 带 source_info/stats/verification/uncertainty/change_log + `self_check` 14 项 + `gates`；`verification.md` 人工复核报告 | verify PASS 14/14，gates 六门全 true；未登记 `[!UNCLEAR]` → C11 FAIL，登记后 PASS（status=partial） |
| 长文分段翻译与结果复用 | `prompt_batches.json` 每批 4 单元，带上一批末段 80 字符上下文、本批术语、全量术语表与 5 条硬指令；脚本全纯标准库、幂等可重复运行 | 6 批任务单；同一交付包重复跑 verify/gain 结果一致 |

## 二、好作品：7 个脚本 + 14 项校验 + 增益探针

**输入**：`/input/case.json`（含 `case_id`、`output_contract`）+ `task.md` + 论文 PDF/txt/md；**输出**：`/app/output/{result.json, bilingual.md, glossary.csv, verification.md}`；工作目录 `/app/work`。

1. `build_skeleton.py`（Step0）：读 output_contract（dict / list / 别名），写含 case_id + 全契约键的 result.json 骨架、`work/ledger.json`、`work/skill_marker.json`。
2. `pdf_text.py`（库）：PDF 文字层提取（逐页 `/Type/Page`→`/Contents`、Flate/LZW/ASCII85、ToUnicode CMap、Tm/Td 坐标）。
3. `segment_units.py`（Step1）：PDF/文本 → 页 → 清洗（纯页码 + 跨页重复页首/页尾带）→ 双栏重排 → 分类成 title/section/abstract/paragraph/figure_caption/table_caption/equation/reference → P/F/T/E/R 单元 + 定位 + 跨页合并；空文字层标 `no_text_layer` 不编造。
4. `glossary_tool.py`（Step2/3）：`candidates` 抽候选（7 条示例）；`lock` 规范化 + 体检（`ok=false` 拦截冲突）；`audit` 生成 `prompt_batches.json`（context_prev、terms_in_batch、glossary_all、masked_src、instructions）。
5. `protect_fill.py`（Step3/4）：`protect` 掩码引用/交叉引用/数字单位（title/section 不掩，图注表注保留编号前缀，equation/reference 原样）；`restore` 回填占位符、缺草稿写 `[!UNTRANSLATED]`、漏占位符写 `[!UNCLEAR]`、组装 `bilingual.md`、更新 stats/source_info/status、**按字段名语义自动补齐 output_contract 字段**。
6. `verify_check.py`（Step5）：**C1–C14 独立复算**（契约 / case_id / 覆盖与 SRC 逐字 / 对齐良构 / 锁定术语与禁用变体 / 术语表自洽 / 占位符残留与回填 / 数字 / 引用 / 否定限定 / 标记登记 / stats 复算 / status 与 verification 自洽 / 产物齐备）；`analyze(..., ablate)`；gates 六门；`--emit-into` 写回 validator_verdict、self_check、gates、verification 四布尔/计数、verification_rounds；写 `verification.md` 与 `verify_check.json`。
7. `gain_probe.py`（Step6）：正常 14 项 vs 退化 3 项（`ablate=all`）双跑 + **11 类污染反例**（漏段/改原文/术语变体/丢数字/占位符残留/未登记 `[!UNCLEAR]`/stats 虚增/契约置 null/产物缺失/术语表冲突/verification 自述造假）+ **3 个边界用例**（参考文献原样保留不误杀、否定缺失被抓、否定保留放行），结果写 `result.gain_evidence`。

**资源**：`resources/terminology-template.csv`（含禁用变体列）、`segment-map-template.csv`、`checklist.md`（24 条人工清单）、`result-template.json`（含 validator_verdict/self_check/gates/gain_evidence 的完整结构）。`examples/` 给出一份合成 2 页 PDF 的实跑 case + result（明确标注示意，非正式案例答案）。

## 三、好效果：本机实跑对照（v1 → v2）

| 指标 | v1（历史提交 141599=77.67） | v2（本包本机实测） |
|---|---|---|
| 脚本能力 | 1 个 `verify_alignment.py`，只校验外部手工产物，无分段/术语/占位符工具 | 7 个脚本覆盖 提文本→分段→术语→保护→组装→复核→增益，确定性步骤 0 模型请求 |
| 契约字段 | 硬编码顶层字段，与 case.json 可能不一致 | 读 output_contract（dict/list 均测），restore 按语义补齐：`translated_units=24`、`glossary`、`bilingual_md`、`verification`、`status` 全非空，C1 PASS |
| 术语执行 | 仅提示层约束 | 4 locked 术语 11 处全部执行、0 禁用变体；改一处为变体即被 C5 抓到 |
| 分段与覆盖 | 口述流程 | 合成 2 页 PDF：27 单元、hf_removed=4、跨页合并、定位齐全；删段/改原文均被 C3/C4 抓到 |
| 校验器 | 5 类粗检，退出码 1/0 | **PASS 14/14 applied，gates 六门全 true，数字 30/30、引用 2/2、占位符残留 0** |
| 增益实证 | 无 | normal PASS(14) / degraded PASS(3)，`delta_checks_executed=11`；污染 **11/11 正常抓到、10/11 退化漏检**（C1 在退化模式仍生效，属预期）；边界 3/3 符合预期 |
| 异常处理 | 文字描述 | 实测三类：无文字层 PDF → status=failed + no_text_layer（verify PASS 12 applied，不编造）；`[!UNCLEAR]/[指代]` 未登记 → C11 FAIL，登记后 PASS(partial)；purity 文本输入 + 列表契约 → PASS 14/14 |
| 输出规模 | — | result.json ≈11.4KB（含 self_check + gain_evidence），远低于 100KB 上限 |

**边界说明**：`gain_probe` 是「校验层正常 vs 退化」两模式对照与污染反例测试，用于证明校验环节带来可测增益，不等同于平台固定案例上基础 Agent 与 Skill Agent 的白板对照；最终质量增益以平台固定 3 案例的实际运行结果为准。
