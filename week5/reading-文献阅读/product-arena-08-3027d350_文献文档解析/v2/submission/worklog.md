# worklog

## v2 重做（第5期 P2-3，mine=72.33→55 实际 best，top=83，gap≈28，nominal used5 待核）

### 诊断（v1/grok 失分根因）
- 我方 v1：只有 SKILL.md + parsing-rules.md + result-template，**零脚本**，纯方法论文档，"实际效果 40 分"靠 LLM 照做，无机械验证、稳定性差。
- grok：pdfkit.py + pdf_struct.py 有脚本，但**无 ToUnicode CMap 解码**（连字/希腊字母/标题乱码）、页码按对象号近似（非逐页映射）、无表格结构解析、双栏重排 yarns x 坐标聚类朴素。
- 双方都缺「拆得清·复杂表格」这一高分缺口，且无 verify/gain 闭环。

### v2 设计决策
1. **确定性脚本 + 模型判断分工**：提取/坐标/CMap/双栏/页眉页脚/章节/图注/参考文献/表格网格/复核全部脚本完成（0 请求），模型只核对与补语义字段。
2. **6 脚本管线**：build_skeleton(骨架+契约台账) → pdf_extract(ToUnicode+页坐标+UTF16/十六进制串) → pdf_structure(结构+双栏+回填) → table_parse(矩形网格) → verify_check(机械复核) → gain_probe(双跑+污染)。
3. **ToUnicode CMap 解码**：bfchar/bfrange 映射字体字形码→Unicode，修复 fi/fl 连字、希腊字母、上下标乱码。
4. **逐页定位**：/Type/Page + /Contents(单引用或数组) 逐页切，页码与原文一一对应；Tm/Td/TD/T* 精确 (x,y)。
5. **双栏重排 + 页眉页脚**：x 聚类分两簇（左→右），首尾重复行剔除计数。
6. **中文标题兜底**：HEADING_RE 加 CN_HEADING_RE（第X节/章 + 编号点 + 中文短语），中文论文也能识别章节。
7. **诚实边界**：扫描图 no_text_layer 不 OCR；不可解码字符计数进 uncertainty；gain_probe 声明校验层对照非白板对照。

### 本地自测（实测）
- 6 脚本 py_compile 全过、退出码恒 0。
- 样例 PDF（1页中文年报）：提取 229 字符、结构 1 标题（"第二节 主要财务数据"）、verify PASS。
- 237 页大 PDF：提取 503700 字符，不崩。
- gain_probe 污染反例（丢章节/空页/丢图注）正常抓 3/3、退化漏检。

### 键归属（多脚本不互相覆盖）
- build_skeleton：case_id/result 骨架/evidence.pdf_path/changes[0]
- pdf_extract：/app/work/pages/*.json + pdf_pages.json
- pdf_structure：pdf_structure.json + 回填 result.sections/figures/tables/formulas/references/paragraphs/structure_summary + evidence.pages + uncertainty + changes
- table_parse：tables.json + tables.md
- verify_check：result.verify_check（--emit-into）
- gain_probe：result.gain_evidence（--emit-into）

### 待办
- 归档 boerproduct → gen-trace → submit（一次，grep attempt_id）。