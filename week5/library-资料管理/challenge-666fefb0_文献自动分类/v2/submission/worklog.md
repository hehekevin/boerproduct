# worklog — challenge-666fefb0 文献与资料自动分类（library-organizer r2）

## v2 重写（week5，2026-12-25）

- 复核题面（107 行：四个整理步骤、五个突破方向、四维评分 40/25/15/10/10 + GitHub 5、资源上限 50 文件/500KB/2MB、预算 64 请求/900 秒；运行契约注明「真实 9 文档资料库修复，含别名、管理员版本说明、元数据、检索/问答与真实回滚/索引操作」）与 v1（attempt 141362，61.3333 分 partial）：v1 是通用「5 方面审稿」模板（`build_skeleton → classify_engine → verify_check → schema_guard → gain_probe`，产出 `severity_rubric/findings/aspect_coverage/report`），不解析真实文件、不输出真实目录与操作日志，与题面错配，是失分主因。
- 决定：按 A 方案推倒重写——新 SKILL、新脚本，放在 `week5/build/challenge-666fefb0/v2/`，v1 原样保留不动。方向定为「真实文件只读、输出复制整理、可回滚、可复跑」的资料库整理器。
- 新建 `scripts/common.py`：JSON 读写、sha256、`ensure_skeleton`（按 `output_contract.fields` 预填契约字段骨架）、`add_claim/add_uncertainty/add_changelog`、`run_safe`（异常与参数错误一律 exit 0）、`map_contract` 关键词映射（≤3 字符 ASCII 短词用词边界）、`norm_key/slug_title/first_author_surname/short` 等文本工具。
- 新建 `scripts/scan.py`（Step 0）：先落骨架再遍历 `/input`；魔数格式探测 pdf/docx/xlsx/pptx/zip/sqlite/image/text/binary/empty；多编码解码与乱码检测；元数据抽取（YAML frontmatter、中英文 `Key: value` 行、别名句、DOI 正则、PDF Info 与 zlib 流文本层、Office `docProps/core.xml`、文件名年份/版本兜底），每条写 `{value,source,quote}`；读取控件 `naming_template/categories/tag_vocabulary/version_order/requests`；写 `work/scan.json` 与 `raw_snapshot.json`。
- 新建 `scripts/classify.py`（Step 1）：10 类规范类型 + 中英文别名表 + 关键词规则；判定顺序 显式类型元数据 → 无文本层/图片/加密 → 文件名与标题 → 正文前 6000 字 → DOI+期刊 → DOI → `other`，每条写 `reasons/evidence`；主题按 `categories` 命中；标签 = 显式 keywords + 受控词表同义合并 + `type:`/`topic:` 前缀（≤8）；命名模板占位符渲染与缺失降级（`unknown/nd/nodoi/novenue/unsorted`）、非法字符清洗、120 字符截断、同名追加 `-N`；目录规则 `{topic}/{type}/{year}` 或 `{type}/{year}`。
- 新建 `scripts/versions.py`（Step 2）：并查集归组（sha256 / DOI（排除勘误与补充材料）/ 归一化标题或别名 + 第一作者姓 + 年份 ±1 / 别名跨文件指向）；组内打分（阶段词 1.0–4.0、无阶段词按类型基准、管理员注记保留 +3 与作废 −3、版本号 0.3×n 上限 1.5、元数据完整度各 +0.15）；每组恰 1 个 `keep`，其余 `exact_duplicate`（同 sha）或 `superseded_version`；组 `basis` 多依据合并（`sha256+doi+title-author-year+alias`）与 `confidence`。
- 新建 `scripts/organize.py`（Step 3）：`--mode plan|apply|rollback|all`；`build_plan` 全部动作为复制（keep → `library/<topic>/<type>/<year>/<new_name>`，重复件 → `library/_archive/duplicates/`，旧版 → `library/_archive/superseded/`）；`apply_plan` 逐条复核 sha、目标冲突先备份到 `_journal/backup/` 再覆盖、写 `_journal/journal.json`；`rollback_last` 跳过零复制的幂等 run；`build_index` 重建 `index.sqlite`（documents 18 列 / works / ops）与 `index.json`；`answer_requests` 回答 search / index / recovery 三类请求（中文 bigram 分词、字段加权、过滤器、`gaps`）；`build_report` 用最终归档路径写 `report.md`；`build_claims` + `map_contract` 填顶层契约字段；`status=complete` 需全部操作复核通过、索引 ok、回滚演练 ok。
- 新建 `scripts/verify.py`（Step 4）：V01 契约字段非空、V02 case_id、V03 status 一致、V04 重遍历 `/input` 清单守恒、V05 library 文件 sha 一致、V06 命名合法唯一无占位符、V07 分类目录与角色一致（按角色判定）、V08 每组恰 1 个 keep 且重复件在归档区、V09 元数据可溯源（独立读取源文件内嵌 `docProps/core.xml` 与 PDF Info/流文本，外加原文/文件名/控制文件）、V10 幂等与计划一致、V11 回滚实测、V12 独立 sqlite 查询一致、V13 请求全答且命中真实文档、V14 报告数字一致且 ≥200 字；FAIL 时降 `status=partial` 并登记 `U-verify-fail`。
- 重写 `SKILL.md`（113 行）：六条硬纪律（输入只读输出只增 / 不编造元数据 / 先规则后猜测 / 保留版本证据 / 可回滚可复跑 / 退出码恒 0 看 JSON）、校验式脚本定位、Step 0–4 命令与产物指引、收尾自检 6 条、失败与降级。
- 新建 `resources/result-schema.md`（输出结构、类型别名表、命名占位符与降级、标签规则、版本打分表、索引表结构、请求类型、V01–V14 明细、契约关键词映射、已知限制）、`resources/naming-templates.json`（5 套模板 + 清洗/归档约定）、`resources/tag-vocabulary.template.json`（同义合并与上下位写法模板）。
- 生成合成演示夹具 `examples/input/`（9 份资料 + case.json + task.md：published 正式版、同 sha 重复下载、v1 预印本、会议版、别名预印本、中文学位论文、数据集说明、补充材料、无元数据扫描件；4 条 requests；14 个契约字段），实跑五步产出 `examples/output/{example-result.json,verify.json,report.md,answers.json,plan.json,index.json,recovery.json,raw_snapshot.json}`（标注示意非正式答案）。
- 新建 `_meta/selftest.py`：5 场景 35 条断言（示例 9 文档全链含回滚/幂等/手动 rollback 再还原/无编造；PDF 文本层/加密/无文本层、DOCX、PNG、空文件、坏 ZIP；自定义模板与跨文件归组；空目录/缺 case/缺 scan/坏参数/verify 如实 FAIL；120 文档性能），全部通过，总耗时约 4.5 秒。
- 新建 `README.md`（生态十项 + 4 条实测 exit 0 自检命令）、`SUBMISSION.md`（好任务/好作品/好效果 + 四维评分落点 + 诚实边界）与本文件；准备归档、precheck、dry-run 后交核对清单，用户确认后只提交一次。

### 自测发现并修复的真实缺陷（都在提交前）

1. 归档件路径 `library/_archive/...` 不含 type/year 段 → V07 原按「必须含类型目录」判 FAIL 13/14；改为按角色判定（归档件在 `_archive/duplicates|superseded`，keep 件路径含 type 与 year_dir 且文件名等于 `new_name`）。
2. V07 重写后引用了 V08 才定义的 `role` 变量 → UnboundLocalError；把 `role = vers.get("doc_role")` 移到 V07 之前。
3. 报告第 2 节用 classify 的草拟 `target_rel`（keep 路径），与最终归档路径不一致 → 改用 plan ops 的 `dest_rel`。
4. recovery 请求回答里把路径写成 `workspace/recovery.json`、`workspace/_journal/journal.json` → 改为 `recovery.json`、`_journal/journal.json`。
5. 版本组依据只显示 `sha256`，掩盖同时命中的 DOI/标题+作者+年份 → 多依据去重排序后合并为 `sha256+doi+title-author-year`。
6. `rollback_last` 取到的是最后一次 `n_copied=0` 的幂等 run，手动回滚清不空 → 优先取最近一个 `n_copied>0` 的 apply run，否则回退最近 apply。
7. `_xml_text` 对已解码的 str 再次 `.decode` 抛异常被吞成空串 → 兼容 str/bytes。
8. 图片/扫描件分支只加 `image` 未加 `no_text_layer` → `flags.extend(["image","no_text_layer"])`。
9. `classify` 在缺 `scan.json` 时 `res` 为空字典无 `result` 键 → 先 `ensure_skeleton` 再继续。
10. V09 只用 scan 的 `text` 判断标题来源，DOCX 的 `docProps/core.xml` 标题被误判为编造 → 新增 `_embedded_blob` 独立读取源 zip 的 `docProps/*` 与 PDF 原始 Info/解压流文本后再比对。

### 本地实测数字（2026-12-25，Python 3.13 / Windows / Git Bash）

- `python3 -m py_compile scripts/*.py`：6 个脚本全部通过。
- `_meta/selftest.py`：5 场景 35 条断言全部通过（0 失败），总耗时约 4.4–4.5 秒；S5 为 120 文档全链 < 5 秒。
- 示例链（`examples/input`）：五步退出码全 0；scan 9 文件 4 请求；classify 7 类；versions 6 组（multi 1、dup 1、superseded 2）；organize 9 操作、final_verified 9、rollback_ok true、idempotent true、index 9 行、4 条回答；verify 14/14 PASS，`status=complete`。
- 再次 `organize --mode all`：最后一次 apply 复制 0 份，verify 仍 14/14 PASS。
- 二进制场景（S2）：带文本层 PDF / 加密 PDF / 无文本层 PDF / DOCX / PNG / 空文件 / 坏 ZIP 共 7 份全部 exit 0，verify 13/13（无请求）PASS。
- README 4 条自检命令实测输出 `OK-1`、`OK-2 14 / 14`、`OK-3`、`OK-4 14 fields`。
- 硬指标：`SKILL.md` 113 行（≤120）；脚本 6 个（≤8）；提交包全部为 UTF-8 文本（无二进制文档、无凭证、无 symlink）；`pre_submit_check.py` 结果见 `_meta/_precheck.json`。

### 待回填

- 归档：`boerproduct/week5/library-资料管理/challenge-666fefb0_文献自动分类/v2/{submission,challenge.json,trace.jsonl}`。
- 平台提交：待用户确认核对清单后以主账号 xingyao（674660）提交一次，回执 attempt 填此处于下。
