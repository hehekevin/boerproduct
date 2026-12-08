# worklog

## v2 重做（第5期 P2-2，mine=72.33 vs top=89.67，gap≈17，used5=0）

### 诊断（v1 失分根因）
- v1 只有 SKILL.md + resources 文档（类型体系/三元组规范/归一规则/模板/清单），**零脚本**。题面评分"实际效果 40 分"要求"真正把一批论文转成带证据的节点与边并交付可查询图谱"，纯方法论文档无法被 Harbor 重放机械验证，只能靠 LLM 逐条照做，稳定性差、可核验性弱。
- 对照 grok 版本：有 kg_build.py 脚本，但实体/关系用**硬编码领域正则**（TiO2/Fe2O3/XRD/SEM/Perovskite/石墨烯…），真实论文（任意领域）正则几乎 0 命中 → "实际效果"同样折戟。且无 verify 闭环、无增益证据。

### v2 设计决策
1. **模型 + 脚本分工**：语义抽取（谁/什么关系/方向）交给模型读原文判断；别名归一、消重、来源绑定、CSV 同源、查询、复核交给确定性脚本——脚本产出才有可复核性。
2. **5 脚本确定性管线**：build_skeleton（骨架+输入盘点+papers.json）→ kg_extract（吸收 LLM 精抽或通用正则打底 + 归一/消重/导出）→ kg_query（Q1~Q4 四类查询）→ verify_check（六项机械复核，判据 validator_verdict）→ gain_probe（正常/退化双跑 + 四类污染反例）。
3. **通用正则打底防 0 命中**：GENERIC_PATTERNS 用 method/task/metric/material 泛化学术词（model/algorithm/classification/accuracy/dataset…），不硬编码领域专名，真实论文必有覆盖。
4. **证据回证硬约束**：verify_check 把 quote 与输入原文（papers.json + case.json）机械比对，unbacked quote 判 FAIL——"查得到回得去"由机器保证而非自述。
5. **跨篇隔离**：每条边只挂一个 source_id；跨篇同名默认不合并、进 conflicts，呼应输入修订"通用术语不代表同一物理样品/模型实例"。
6. **诚实边界**：gain_probe 声明的 delta 是"校验层正常/退化两模式对照"，非平台"基础 Agent vs Skill"白板对照。

### 键归属（多脚本不互相覆盖）职则
- build_skeleton：case_id/result.source_ids/result.n_paragraphs/change_record[0]
- kg_extract：result.entities/result.triples/result.ambiguous/outputs + change_record[extraction]
- kg_query：result.queries/result.conflicts + change_record[queries]
- verify_check：result.verify_check（--emit-into）
- gain_probe：result.gain_evidence（--emit-into）

### 本地自测（Plan）
- 5 脚本 python -m py_compile 全过；退出码全 0。
- 合成双论文例（example-case.json）跑通：entities/triples 生成、verify PASS。
- gain_probe 污染反例正常模式抓 4 项污染、退化模式漏检。

### 待办
- 本地全链路自测通过后 gen-trace → 归档 boerproduct → submit（一次，直接 grep attempt_id）。