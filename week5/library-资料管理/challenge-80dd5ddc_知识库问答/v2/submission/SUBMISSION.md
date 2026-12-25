# SUBMISSION — library-qa（challenge-80dd5ddc 科研知识库问答）

## 好任务

科研资料库里真正的难题不是「检索不到」，而是「答案看上去通顺、引用却对不上」：同一篇论文有预印本、会议版、正式版和重复下载，某些文件没有文本层，管理员在注释里写「以此为准 / 已作废」，而提问者要的是能回到**具体文件、具体版本、具体段落**的答案；库里没有依据时敢说「没有」并说明缺什么；换个人拿着记录能重跑一遍。题面把这三件事写成判断标准，并列出五个方向（多文件检索、带来源引用问答、证据回链、不确定性提示、目录元数据与版本管理）。

真实难点有三处：

1. **引用必须落到底**：不是「参见某文」而是逐字引文 + 文件 / 段落 / 行号 / 字符区间 + 源文件 sha256，且引文来自程序切片而不是手写。
2. **没有依据要敢说没有**：覆盖不足、问题无实词、数值冲突、文件不可读，四种情况各自的处置方式不同，处置结果要写进结构化字段，不能只写在正文里。
3. **重复与版本不能当新证据用**：同 sha256 是重复下载，同 DOI/标题+作者+年份/别名是同一作品的不同版本；检索要按组去重、保留件优先，引用旧版要降置信并注明保留件。

## 好作品

交付一套纯 Python 3 标准库的五步流水线（6 个脚本，`SKILL.md` 108 行），把「脚本负责建库、检索、切片与自证，模型负责读题与核对」拆开：

- **Step 0 `scan.py`（只读盘点）**：先落全 18 个契约字段骨架；遍历 `/input` 记录 `doc_id/rel_path/sha256/size/format/text_status/encoding/文本`；魔数探测 `pdf/docx/xlsx/pptx/zip/sqlite/image/text/binary/empty`；多编码解码（BOM、UTF-16、UTF-8、GB18030、Big5、latin-1）；元数据抽取覆盖 YAML frontmatter、中英文 `Key: value` 行、别名句（`别名/曾用标题/formerly/aka`）、DOI 正则、PDF Info 与文本层首行、Office `docProps/core.xml`、文件名年份/版本兜底，每条带 `source` 与 `quote`；读取控件（`naming_template/categories/tag_vocabulary/requests`，含 `action` 与过滤器），写 `raw_snapshot.json` 供独立复核。
- **Step 1 `classify.py`**：10 类规范类型与中英文别名、显式元数据优先的判定顺序、主题与受控标签、命名模板渲染与缺失降级。
- **Step 2 `versions.py`**：并查集四类依据（同 sha256、同 DOI、归一化标题或别名 + 第一作者姓 + 年份 ±1、别名跨文件指向）；组内打分（阶段词 1.0–4.0、管理员注记 ±3.0、版本号 0.3×n、元数据完整度 +0.15、副本名 `(1)/副本/copy` −0.5）；每组恰 1 个 `keep`，其余 `exact_duplicate` / `superseded_version`。
- **Step 3 `qa.py`（建库、检索、作答、报告）**：按空行切段落、超 700 字符按句切分，单元带 `unit_id/para_no/line_start/line_end/char_start/char_end`；BM25（k1=1.4,b=0.6）+ 题名/别名/关键词/标签命中加权 0.35×idf；请求分 `search/index/recovery`，题型分 `list/yesno/numeric/compare/factoid`；支持 `year/author/type/tag/topic/role/format/doc_id` 过滤与 keep 优先的组去重；每条 claim 取命中权重最大的一句作逐字引文，并给出坐标与源文件 sha256；数值型多来源不一致判 `conflict` 并列不取舍；覆盖不足判 `insufficient_evidence`，`gaps` 写明 `no_evidence`（含 `oov_terms/content_terms/best_wcov/n_units_checked`）或 `no_query_terms`，不可读文件文件名命中时追加 `unreadable_source`；写 `kb.json`、`kb_index.json`、`answers.json`、`report.md`（6 节 + “统计：”行），按精确名映射 `QA_FIELD_MAP` 填满顶层契约字段（映射结果记在 `result.contract_fill`）。
- **Step 4 `verify.py`（16 项独立机检，代码不引用 qa.py 内部函数）**：V01 契约字段齐全非空；V02 状态与结构；V03 独立重遍历 `/input` 比对清单守恒；V04 重算知识库指纹与 `kb_index` 一致；V05 引文逐字（`源文[char_start:char_end] == quote`）且源文件 sha256 一致；V06 段落/行号/单元边界坐标；V07 引文—回答—引用清单三处一致；V08 请求覆盖与状态；V09 弃答诚实性（必须无引文且有缺口）与作答门槛（最高 wcov ≥ 阈值）；V10 数值冲突；V11 版本与去重处置；V12 检索命中真实；V13 报告计数与引文落盘；V14 元数据绑定与只读快照；V15 不确定性登记；V16 不可读文件缺口提示。FAIL 时降 `status=partial` 并登记 `U-verify-fail`，不伪造通过。
- 配套：`README.md`（生态十项 + 4 条实测 exit 0 自检命令）、`resources/result-schema.md`（切分与坐标规则、BM25、阈值表、状态表、题型、claim 结构、版本打分、契约映射、V01–V16、限制）、`resources/naming-templates.json`、`resources/tag-vocabulary.template.json`、`examples/`（9 文档合成演示输入与实跑产物，标注示意非正式答案）。

相对 v1（attempt 141363，61.0 分 partial）：v1 是通用「5 方面审稿」模板（`severity_rubric/findings/aspect_coverage/report`，逐条问题带 quote/严重度/建议），不解析真实文件、不建段落级知识库、不产出逐字引文与坐标回链，与题面「多文件检索、带来源引用问答、证据回链、不确定性提示」错配；v2 用新 SKILL 与新脚本整体重写，把只读扫描、版本归组、段落级索引、BM25 检索、逐字引文切片、弃答与冲突、16 项独立机检全部接上。

## 好效果

**本地已测**（合成夹具，Python 3.13，Windows，`_meta/selftest.py` 6 场景 56 条断言全部通过）：

- **示例 9 文档全链**：9 份文件（published 正式版、同 sha 重复下载、v1 预印本、会议版、带别名的预印本（含 `Alias:` 别名句）、中文学位论文、数据集说明、补充材料、0 字节无文本层扫描件）→ 类型 7 类；版本组 7 个（G01 依据 `sha256+doi+title-author-year`：keep D01 / exact_duplicate D02 / superseded_version D03；副本 D02 因 `copy_name_penalty` −0.5 未抢到 keep）；切分 33 个段落单元（可检索 8 份，D06 不可读进 `kb.unreadable`）；12 条请求全处理：answered 9 / insufficient_evidence 2 / conflict 1，逐字引文 12 条（C001–C012）。
- **逐题落点**：Q02 数值 0.72（D01 CASP14 句）；Q03 训练集规模两来源不一致（D07 20,000 vs D01 12,000）→ `conflict` 并列 + conflict gap；Q04 中文数值 2.1 dB（D09）；Q05 数值 1.6 dB（D08，且弱相关文档被 `min_wcov_second=0.50` 挡住未造成假冲突）；Q06 yesno 作答；Q07 compare 2 claims；Q08 无依据 → `insufficient_evidence` + `no_evidence`（7 个 oov 词）；Q09 扫描件问题 → `insufficient_evidence` + `no_evidence` + `unreadable_source`(D06)；Q10 index 给出 33 单元/7 组/指纹 2739a579；Q11 recovery 只读声明；Q12 `year:2024` 过滤只剩 D07。
- **机检与自证**：`verify` 16/16 PASS，`status=complete`，18 个契约字段全部非空且映射来源为 `qa:*`/`top-level`（无 `fallback`）；每条 quote 独立复核 `源文[char_start:char_end] == quote`；报告「统计：」行精确匹配 `统计：文档 9 份｜可检索 8 份｜段落单元 33 个｜请求 12 条（已回答 9、证据不足 2、证据冲突 1）｜引文 12 条`。
- **缺陷检出能力（自测场景）**：篡改一条引文 → V05 FAIL、`status=partial`、`U-verify-fail`；篡改 D09 的 `char_start`/`line_start` → V05/V06 FAIL；把弃答题 Q08 改成 `answered`+`high` 但无引文 → V08/V09 FAIL；缺 `scan.json` 只跑 `qa.py` → exit 0、`status=partial`、`U-qa-noscan`，再跑 verify 不崩且如实 FAIL；坏参数、空输入目录 → exit 0。
- **边界与性能**：空白文件（`"   \n\n"`）判不可读；全停用字问题 `的了吗？` → `insufficient_evidence` + `no_query_terms`；有唯一数值的问题（5300 W/mK）→ answered；40 文档 × 10 段落 + 22 请求全链约 2.1 秒（预算 900 秒）。
- 自测中抓出并修复的真实缺陷（都在提交前）：重复副本因 mtime 更新被选为 keep → 加 `copy_name_penalty`；Q05 被弱相关文档的数值带出假冲突 → 次要引文 `min_wcov_second=0.50`；Q07 中文对比题因 bigram 被停用字切碎低于门槛 → 扩充 `STOP_ZH_CHARS/QSTOP_ZH_BG`；`discuss` 误入 oov → `QSTOP_EN` 补动词；`qa_fill` 把「检索」误映射到 `knowledge_base` → 改精确名映射表 `QA_FIELD_MAP` + 调整关键词顺序；V11 取了 manifest 不存在的 `source_rel` 键 → 单列比对 `rel_path`；`scan.py` 把 `readable` 恒置 True 导致 V15 误判 → `qa.py` 按可切出单元判定 `readable`；V15 改以 `n_units==0` 推导不可读集合并校验 `readable` 互补。

**对评分维度的落点**：

- 实际效果（40）：每份文件有类型、元数据、角色与版本组；每个论断落到具体文件/版本/段落/行/字符区间；没有依据与数值冲突分别识别并写进 `gaps/failures/uncertainties`；16 项机检覆盖输入守恒、指纹、坐标、三处一致、版本处置与报告计数，支持独立复核。
- 使用增益（25）：同一输入 5 条命令完成「盘点 → 分类 → 版本归组 → 建库检索作答 → 机检」，替代人工翻文件、逐句找原文、手工核对引文与版本；复跑指纹不变。
- 创新增益（15）：段落级单元 + 字符/行号双坐标 + 逐字切片式引文（claim 必为源文子串）；覆盖门槛驱动的弃答（含 oov 与 best_wcov 证据）；数值型多来源冲突判定；keep 优先的版本组去重；不引用 qa 内部函数的 16 项独立机检。
- 可靠体验（10）：退出码恒 0、缺前序产物只降级不崩、FAIL 如实降 `partial`；加密/扫描件/空文件/坏 ZIP 全部识别登记；脚本定位校验式。
- 生态贡献（10）：README 生态十项 + 4 条实测自检命令、`result-schema.md` 规则/阈值/V01–V16 全表、可复用的模板与词表、可独立复用的扫描/归组/切片/机检脚本。

**诚实边界**：以上均为本地合成夹具实测数字，不代表平台白板成绩，也未做「可关闭开关」的消融两臂对照；`examples/output` 仅示意输入形态与输出结构，不是评测正式案例或预置答案；不做 OCR，抽取式作答不做改写与跨语言翻译，数值冲突按数值字面比较，版本归组为启发式打分。
