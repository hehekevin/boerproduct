# SUBMISSION — Reading 01 · Research PDF Parsing（pdf-paper-parse v3）

## 一、好任务：对着题面四问与五方向交付

题面要求「回答问题，也给出依据」，按四问（提得全 / 排得对 / 拆得清 / 核得回）与五方向（多栏阅读顺序、复杂表格、章节与版式结构、公式与特殊字符、扫描版 PDF 与 OCR）评判。本包逐条对应：

| 题面要求 | 本包落点 | 可核验证据 |
|---|---|---|
| 提得全：正文/图注/表注/参考文献逐字提取，页眉页脚剔除 | `pdf_extract`（ToUnicode CMap、逐页 `/Contents`、Tm/Td 坐标）→ `pdf_structure`（纯页码正则 + **跨页重复页首/页尾带**剔除） | 合成 2 页 PDF：hf_removed=4；verify C8 独立复算「纯页码 + 重复带出现次数 ≤ 剔除数」；C10 抽样逐字回证 0 unbacked |
| 排得对：多栏阅读顺序 | `detect_two_column`（x 聚类、中缝判据）+ `reorder_two_column`（左栏→右栏） | two_column_pages=1；verify C6 按源页 x 分布独立复算一致 |
| 拆得清：章节/题注/参考文献/公式/表格 | 章节（英/中编号标题）、图/表题注分类、参考文献起点与条目切分、公式线（数学符号判据）、**表格网格（`re` 矩形 + `m/l/h` 线段两路）** | 合成 PDF：headings=6 figs=2 tables=1 refs=2 formulas=1；table_parse 得 4×3 表 12 格（cells=Sample/Coating/sigma (mS/cm) + S1/S2/S3 三行），verify C9 复算并在源文本线逐格回证 |
| 核得回：每块可定位、读不出的如实标注 | 每块带 page + (x,y)；不可解码计数进 uncertainty；无文字层标 `no_text_layer` 且不输出正文 | verify C3/C4/C5/C7/C10/C11/C12；空内容流测试：status=failed_with_cause + uncertainty.no_text_layer + paragraphs=[] |
| 扫描版 PDF 与 OCR | 诚实边界：不 OCR、不编造，标注 `no_text_layer` 并说明需 OCR | S8 实测 |

## 二、好作品：可复用的确定性管线 + 机械校验闭环

**6 个纯标准库脚本（0 模型请求）**，退出码恒 0，任何一步失败也交付可解析的 result.json：

1. `build_skeleton.py`（Step0）：argparse；contract 兼容 dict / 字段 list / `fields|required_fields` / 缺省回退；递归找 PDF；写 `ledger.json` + `skill_marker.json`。
2. `pdf_extract.py`（Step1）：`/Type/Page`→`/Contents` 逐页映射；FlateDecode/LZW/ASCII85；ToUnicode CMap（bfchar/bfrange）；Tm/Td/TD/T* 坐标；页级 `{stem}.json` + `{stem}.txt` + `pdf_pages.json`。
3. `pdf_structure.py`（Step2）：双栏判定与重排；跨页重复页眉页脚带剔除；英/中编号标题；图/表题注；参考文献起点与条目；公式线；保真计数；**契约回填（规范六键 + 词根别名映射 + unknown 兜底）**；无文字层 → failed_with_cause；status_reason/evidence.coverage 补齐。
4. `table_parse.py`（Step3）：**v3 重写**。统一 tokenize 内容流，`m/l/h` 路径段与 `re` 四边都还原为线段；共线聚类 + 区间合并；竖线按 y 区间连通成网格；横线覆盖率 ≥60%；逐页带 page；按 `(x,y)` 把文本线落格（行自上而下、列自左而右）；表题注配对；真实单元格 Markdown；`--result` 并入 `result.result.tables[].grid`；无竖线三线表不臆造。
5. `verify_check.py`（Step4）：**v3 重写**。C1–C14 逐项从源文本线/结构报告/网格/契约独立复算；`analyze(..., ablate)` 细粒度引擎；gates 六门；`--emit-into` 写 `validator_verdict/self_check/gates/unbacked_numbers/changelog`。
6. `gain_probe.py`（Step5）：**v3 重写**，直接 `from verify_check import analyze`；正常 14 项 vs 退化 3 项双跑；7 类污染反例；写 `result.gain_evidence` 与 `work/gain_evidence.json`；声明「校验层两模式对照 ≠ 平台白板对照」。

**校验器 14 项**（每条都可复算，不是自证）：C1 契约齐全非 null｜C2 case_id｜C3 页数三方一致｜C4 章节锚定+逐字回证+sections 一致｜C5 题注逐字回证 + result.figures/tables 条目合法｜C6 双栏页数独立复算｜C7 公式线含数学符号+回证｜C8 页眉页脚独立复算 + 正文不残留纯页码｜C9 网格行列/cells 维度/单元格逐字回证/题注登记/有网格线不得 0 表/result 已并入网格/tables.md 同步｜C10 抽样证据回证（unbacked_numbers）｜C11 不可解码诚实登记｜C12 无文字层诚实标注｜C13 verdict/status 枚举与自洽｜C14 顶层结构类型。

**资源**：`resources/parsing-rules.md`（9 条：页眉页脚带、双栏、跨页合并、题注配对、章节层级、参考文献、公式、定位、表格网格两路规则）；`resources/result-template.json`。

## 三、好效果：本机实测对照（v2 → v3）

| 指标 | v2（旧包实测） | v3（本包实测） |
|---|---|---|
| `m/l` 线段 4×3 网格表格 | `n_tables=0`（只认 `re`，BUG） | **`n_tables=1`，4×3，12 格全填**（Sample/Coating/sigma (mS/cm)；S1 None 1.2；S2 LiNbO3 2.8；S3 Al2O3 2.1），`merged_result=1` |
| 表格单元格文本 / tables.md | 空骨架，全空行 | 真实单元格 + 非空 Markdown（表题注 Table 1 自动配对） |
| 页眉页脚剔除（合成 2 页） | hf_removed=2（期刊页眉行留在正文） | **hf_removed=4**（跨页重复带 + 纯页码），C8 独立复算通过 |
| 校验项 | 6 项粗检，hf 恒 PASS、captions 仅 WARN | **14 项独立复算，PASS，14/14 applied，gates 全 true，unbacked=0** |
| 退化/增益对照 | gain_probe 自带 3 条规则与校验器不一致 | normal PASS(14 项) / degraded PASS(3 项)，`delta_checks_executed=11`；污染反例 **7/7 正常抓到、7/7 退化漏检** |
| `result.figures` 回填 | 误写 `{"id":"text","page":"page"}` | `{"id":"Figure 1. …","caption":"…","page":1}`，C5 校验条目合法性 |
| 契约非规范键名 | 留 null → C1 FAIL | 词根别名回填（outline/bibliography/full_text/table_list），映射不了填 unknown + uncertainty；C1 PASS |
| 无文字层扫描件 | status=success（不诚实） | failed_with_cause + uncertainty.no_text_layer + paragraphs=[]；verify PASS |
| 产物体量 | — | 示例 result.json ≈10.4KB（< 100KB 运维约束） |

**诚实边界**：以上均为本机合成 PDF 的确定性实测，污染反例是校验层对照，**不是**平台「基础 Agent vs 参赛 Skill」白板对照（该对照由平台生成）。示例 PDF 为二进制不随包分发，版面与预期输出见 `examples/README.md`。
