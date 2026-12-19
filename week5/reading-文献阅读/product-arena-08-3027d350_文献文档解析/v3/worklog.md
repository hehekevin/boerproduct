# worklog — product-arena-08-3027d350（Reading 01 · Research PDF Parsing）v3

## 历史（v2）
- v2 建了 6 脚本链（build_skeleton/pdf_extract/pdf_structure/table_parse/verify_check/gain_probe），文本层+CMap+双栏+头尾剥离可跑；历史提交 141597=55、150359=53，场最高 84。
- v2 遗留问题（本机复测确认）：table_parse 只认 re 矩形，m/l 线段网格返回 0 表；单元格不填、无页码、--pages-dir 未用；verify_check 仅 6 项粗检（hf 恒 PASS、captions 仅 WARN）、无 analyze/ablate、无 self_check/gates；gain_probe 自带不一致的 3 条规则；pdf_structure 回填 figures/tables 误写 {"id":"text","page":"page"}；契约 list 形态不兼容；无 SUBMISSION.md；examples 为空。

## v3 重做（2026-12-19）
- 重新读题（98 行 task.md）：四问（提得全/排得对/拆得清/核得回）+ 五方向（多栏顺序、复杂表格、章节与版式、公式与特殊字符、扫描版 OCR）+ Runtime contract（PDF 无预抽取答案层）。
- 重写 table_parse.py：内容流 tokenize 覆盖 m/l/h/re 两路矢量线，共线聚类+区间合并，竖线 y 重叠连通成网格，横线覆盖 ≥60%，逐页关联 /Type/Page→/Contents，按 (x,y) bisect 把文本线落单元格，表题注配对 Table N，输出真实 cells + 非空 tables.md + 每页 h_lines/v_lines/n_tables 统计；--result 把网格并入 result.result.tables[].grid。
- 本机复测 table_parse：合成 2 页 PDF 的 m/l 4×3 网格由 0 表 → 1 表 12 格（Sample/Coating/sigma (mS/cm)；S1/S2/S3），题注 Table 1 自动配对，merged_result=1。
- 重写 verify_check.py：C1–C14 逐项独立复算（契约/ case_id / 页数三方一致 / 章节锚定逐字回证 / 题注回证 + result.figures/tables 条目合法 / 双栏独立复算 / 公式线 / 页眉页脚独立复算 / 表格网格 + 单元格回证 + 有网格线不得 0 表 + 并入 result + tables.md 同步 / 抽样证据回证 unbacked / 不可解码诚实 / 无文字层诚实 / 枚举自洽 / 顶层类型）；新增 analyze(res, structure, tables, ablate, case, pages_doc, tables_md_text)；--ablate all 关闭 C3–C12、C14；--emit-into 写 validator_verdict/self_check/gates/unbacked_numbers/changelog；无文字层时跳过 C4。
- 重写 gain_probe.py：from verify_check import analyze；正常 14 项 vs 退化 3 项双跑，delta_checks_executed=11；注入 7 类污染反例（丢章节/pages=0/编造题注/页锚 999/表格首格造假/有网格线却 0 表/不可解码未登记），要求正常抓到、退化漏检；写 result.gain_evidence 与 work/gain_evidence.json；显式声明非平台白板对照。
- 加固 build_skeleton.py：argparse；contract 兼容 dict/list/fields|required_fields/缺省回退；递归找 PDF；写 ledger.json + skill_marker.json。
- 修 pdf_structure.py：回填 figures/tables 条目为 {id, caption, page}（修掉 {"id":"text","page":"page"} 脏数据）；新增跨页重复页首/页尾带（y>730 或 y<70 同文本 ≥2 页）剔除，示例 hf_removed 2→4；status_reason 写实际解析摘要；evidence.coverage 填 pages/chars/hf/two_col/undecodable；全文档 0 字符 → failed_with_cause + uncertainty.no_text_layer + paragraphs=[]；契约键词根别名回填（outline/bibliography/full_text/table_list），映射不了填 unknown + uncertainty。
- 全链实测（合成 2 页文本层 PDF）：build_skeleton contract=6；pdf_extract pages=2 chars=1108；pdf_structure pages=2 headings=6 figs=2 tables=1 refs=2 hf_removed=4 two_col=1 undecodable=0；table_parse n_tables=1 filled_cells=12 merged_result=1；verify_check PASS 14/14 gates 全 true unbacked=0；gain_probe normal PASS(14)/degraded PASS(3) 污染 7/7 抓到、7/7 退化漏检；result.json ≈10.4KB。
- 边界情形实测：契约 list + 别名键（paper_title→unknown+uncertainty，其余按词根映射，verify PASS）；无文字层空内容流 PDF（failed_with_cause + no_text_layer，verify PASS 13 项 applied）。
- 文档重写：SKILL.md（v3 协议 + 五步 + 14 项校验表 + 表格两路规则 + 异常表）、README.md（v2→v3 诊断表 + 9 项自测表）、resources/parsing-rules.md（9 条，含跨页重复带与表格网格两路规则）、resources/result-template.json、examples/（example-case + 实跑 example-result + README 说明 PDF 不随包分发）、新增 SUBMISSION.md（好任务/好作品/好效果三块）。
- 本地 pre_submit_check ok → 发布 boerproduct v3 → 生成 trace 并 validate → dry-run → submit（只提交一次，观察 contest_upload_quota）。
