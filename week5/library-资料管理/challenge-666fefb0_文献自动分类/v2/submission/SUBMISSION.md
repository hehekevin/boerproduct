# SUBMISSION — library-organizer（challenge-666fefb0 文献与资料自动分类）

## 好任务

科研人员的资料库不是一份整齐的文献列表，而是混杂着期刊论文、预印本、会议论文、学位论文、补充材料、数据集和扫描件的目录，里面还有重复下载、同一篇的多个版本、改名与别名、管理员写下的「以此为准 / 已作废」说明。题面要求参赛 Skill 在组织方提供的 3 个固定案例上完成**真实**的资料整理：把每份文件归入目录层级、补齐可核对的元数据、按统一模板重命名、识别重复与版本差异、批量整理并输出可检索的清单，同时回答案例给出的检索/索引/恢复请求；并把「跳过、失败、冲突、恢复」逐条记录。

真实难点有三处：

1. **必须动真格**：题面明确批评「只给一段建议清单却不真正改动目录」「按标题关键词猜类型、缺失时凭空补 DOI」「改名去重不可逆、直接覆盖或删除」。所以整理结果必须是磁盘上真实的目录与文件，且每一步都能回滚、能复跑。
2. **同一份文件只能来自它自己**：元数据只能从真实文件（Office `docProps/core.xml`、PDF Info 与文本层、YAML frontmatter、`Key: value` 行、文件名）或案例控制文件里取得；缺失就如实留空并降级命名，不能编造。
3. **版本与去重是判断而非删除**：同 sha256 是重复下载，同 DOI/标题+作者+年份/别名是同一作品的不同版本；要按阶段（正式版/会议/录用/修订/预印本/草稿）与管理员注记决定哪份保留、哪份归档，且绝不删除。

## 好作品

交付一套纯 Python 3 标准库的五步流水线（6 个脚本，`SKILL.md` 113 行），把「模型负责读题与核对、脚本负责真实整理与留痕」拆开：

- **Step 0 `scan.py`（只读盘点）**：先落全契约字段骨架；遍历 `/input` 记录 `doc_id/rel_path/sha256/size/format/text_status/encoding/文本`；按魔数探测 `pdf/docx/xlsx/pptx/zip/sqlite/image/text/binary/empty`；多编码解码（BOM、UTF-16、UTF-8、GB18030、Big5、latin-1 乱码检测）；元数据抽取覆盖 YAML frontmatter、中英文 `Key: value` 标签行、别名句（`别名/曾用标题/formerly/aka`）、DOI 正则、PDF Info 与文本层首行、Office `docProps/core.xml`、文件名年份/版本兜底，每条带 `source` 与 `quote`；同时读取案例控件（命名模板、`categories`、`tag_vocabulary`、`requests`），写 `raw_snapshot.json` 供独立复核。
- **Step 1 `classify.py`（分类/标签/命名）**：10 类规范类型与中英文别名表、显式元数据优先的判定顺序（显式类型 → 无文本层/加密 → 文件名标题 → 正文 → DOI+期刊 → DOI → `other`），每条写 `reasons`；标签 = 显式 keywords + 受控词表同义合并 + `type:`/`topic:` 前缀，封顶 8 个；按模板占位符（作者/年份/标题/期刊/DOI/版本/类型/主题/id/原文件名）渲染，缺失降级为 `unknown/nd/nodoi`，非法字符清洗、120 字符截断、同名追加序号；目录规则 `{topic}/{type}/{year}` 或 `{type}/{year}`。
- **Step 2 `versions.py`（去重与版本）**：并查集四类依据（同 sha256、同 DOI、归一化标题或别名 + 第一作者姓 + 年份 ±1、别名跨文件指向）；组内打分（阶段词 1.0–4.0、管理员注记 ±3.0、版本号 0.3×n、元数据完整度 +0.15），最高分留 `keep`，其余判 `exact_duplicate` 或 `superseded_version`；组依据合并为 `sha256+doi+title-author-year` 并给置信度。
- **Step 3 `organize.py`（整理/回滚/索引/问答/报告）**：`--mode plan|apply|rollback|all`。计划与执行分离，全部操作为**复制**：`keep` 进 `library/<topic>/<type>/<year>/<new_name>`，重复件进 `library/_archive/duplicates/`，旧版进 `library/_archive/superseded/`；每份复制后复核 sha，逐条写 `_journal/journal.json`；`--mode all` 顺序执行 apply → 回滚演练 → re-apply → 再次 apply 幂等复核（应 0 复制）→ 重建 `index.sqlite`（documents/works/ops 三表）与 `index.json` → 回答请求（`search` 分词含中文 bigram、字段加权、过滤器、`gaps`；`index` 重建统计；`recovery` 回滚记录）→ 写 `report.md`、`claims`、`failures`，按 `output_contract` 关键词映射填充顶层契约字段。
- **Step 4 `verify.py`（14 项独立机检）**：重新遍历 `/input` 比清单；核对 library 文件 sha；检查命名合法唯一、分类目录与角色一致、每组恰 1 个 keep；独立打开源文件（docx/pptx/xlsx 的 `docProps/core.xml`、PDF Info 与 zlib 流文本）与原文/文件名/控制文件比对，确认标题与 DOI 可溯源不编造；实测幂等与计划一致；独立 sqlite 查询核对索引；核对请求命中真实文档与报告计数；FAIL 时如实降 `status=partial` 并登记 `U-verify-fail`。
- 配套：`README.md`（生态十项 + 4 条实测 exit 0 自检命令）、`resources/result-schema.md`（规则表、打分表、索引表、V01–V14、契约映射、限制）、`resources/naming-templates.json`（5 套模板与降级/归档约定）、`resources/tag-vocabulary.template.json`（词表模板）、`examples/`（9 文档合成演示输入与实跑产物，标注示意非正式答案）。

相对 v1（attempt 141362，61.3333 分）：v1 是通用「5 方面审稿」模板（`severity_rubric/findings/aspect_coverage/report`，逐条问题带 quote/严重度/建议），不解析真实文件、不产出真实目录与操作日志，与题面「真正改动目录、可回滚、可复跑」的要求错配；v2 用新 SKILL 与新脚本整体重写，把扫描、分类命名、版本归组、真实复制与回滚、索引问答、独立机检全部接上。

## 好效果

**本地已测**（合成夹具，Python 3.13，Windows，`_meta/selftest.py` 5 场景 35 条断言全部通过）：

- **示例 9 文档全链**：9 份文件（1 篇 published 正式版、1 份同 sha 重复下载、1 份 v1 预印本、1 份会议版、1 份带别名预印本、1 份中文学位论文、1 份数据集说明、1 份补充材料、1 份无元数据扫描件）→ 分类 7 类；归为 6 组（多成员组 1：keep 1、exact_duplicate 1、superseded_version 2，依据 `sha256+doi+title-author-year`）；9 个复制操作全部复核 sha 一致；回滚演练移除 9、恢复 0、错误 0 后重新应用；第三次 apply 复制 0 份（幂等）；手动 `--mode rollback` 后 library 清空、再次 apply 还原 9 份；索引 documents 9 行 / works 6 行 / ops 9 行；4 条请求（2 条检索、1 条索引、1 条恢复）全部作答且命中真实 doc_id；无元数据文件保持降级命名、不编造；`verify` 14/14 PASS，`status=complete`。
- **二进制与异常格式**：带文本层 PDF（Info 标题 + 文本抽取）、加密 PDF、无文本层 PDF、DOCX（`docProps/core.xml` 标题/作者/年份）、PNG 扫描件、空文件、坏 ZIP 共 7 份全部不崩溃、如实记账、V09 溯源通过（其中 DOCX 标题通过独立读取 `core.xml` 验证，不依赖 scan 自述）。
- **自定义规则**：命名模板含 `{venue}/{doi}`、标签同义合并、无 DOI 的标题+作者+年份归组、别名跨文件归组全部按预期生效。
- **降级**：空目录、缺 `case.json`、缺 `scan.json`、坏参数、verify 应失败场景——全部 exit 0 并把结论写进 JSON（`partial`/`FAIL`），不伪造通过。
- **性能**：120 文档小资料库全链 < 5 秒。
- 自测中抓出并修复 10 个真实缺陷（全部在提交前）：归档件被要求放在类型目录导致 V07 误判（改为按角色判定）；V07 过早引用 `role` 变量触发 UnboundLocalError；报告用草拟路径而非最终归档路径；回滚回答里路径多写了 `workspace/` 前缀；组依据只显示 `sha256` 掩盖其他依据（改为多依据合并）；回滚取到 `n_copied=0` 的幂等 run（跳过零复制 run）；DOCX 的 `_xml_text` 对 str/bytes 不兼容；PNG 扫描件缺 `no_text_layer` 标记；classify 缺 scan 时 `res` 无 `result` 键报错（改为先落骨架）；V09 未独立读取源文件内嵌元数据导致 DOCX 标题被误判为编造（改为独立读 `docProps/core.xml` 与 PDF Info/流文本）。

**对评分维度的落点**：

- 实际效果（40）：每份文件都有归属、标签、规范名与磁盘上的真实复制件；重复与版本关系有依据和角色；操作日志、哈希、回滚与索引可独立复核；六类要素（文件类型、元数据字段、目录层级、重复文件、版本差异、权限/来源）在 `inventory/manifest/failures` 逐一交代。
- 使用增益（25）：同一输入 5 条命令完成「盘点 → 分类命名 → 版本归组 → 真实整理与回滚 → 索引问答 → 机检」，替代人工改名、逐份核对元数据与手工建索引；复跑幂等，二次运行 0 复制。
- 创新增益（15）：多依据并查集归组 + 阶段/管理员注记打分选保留件；可回滚的复制式整理（先备份冲突再覆盖）；从原始文件内嵌元数据与原文独立溯源的反编造机检（V09）；请求驱动的检索/索引/恢复三类问答。
- 可靠体验（10）：退出码恒 0、失败也落 JSON 并如实标注 `partial`；加密/扫描件/空文件/坏 ZIP 全部识别并登记；同名冲突自动备份；脚本定位校验式。
- 生态贡献（10）：README 生态十项 + 4 条实测自检命令、`result-schema.md` 规则与映射文档、可复用的命名模板库与词表模板、可独立复用的扫描/归组/回滚/机检脚本。

**诚实边界**：以上均为本地合成夹具实测数字，不代表平台白板成绩，也未做「可关闭开关」的消融两臂对照；`examples/output` 仅示意输入形态与输出结构，不是评测正式案例或预置答案；PDF 为轻量文本层解析不做 OCR，旧二进制 Office 与 7z/rar 不解析，标题+作者+年份归组要求归一化标题长度 ≥ 8，版本排序为启发式打分。
