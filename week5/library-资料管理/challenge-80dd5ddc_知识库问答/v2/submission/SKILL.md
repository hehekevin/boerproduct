---
name: library-qa
description: 面向科研资料库的带来源引用问答技能。只读扫描 /input 下真实文件（文本/Markdown、PDF、DOCX/XLSX/PPTX、图片、ZIP 等），抽取库内元数据与别名，用 sha256/DOI/标题+作者+年份/别名归组去重并区分预印本与正式版；把可读文档切成带坐标（doc_id/段落/行号/字符区间）的段落级单元，建 BM25+元数据加权的知识库索引，逐条回答检索/问答/索引/恢复请求：每个论断都给逐字引文与定位回链，证据不足或数值冲突时明确说“没有/不一致”并写明缺什么，绝不编造；最后做 16 项独立机检。不修改或删除输入文件。
---

# 科研知识库问答（library-qa）

## 何时使用

运行期输入为 `/input/case.json` 与 `/input/task.md`，以及 `/input` 下的一批真实资料文件（常见 9 份左右：期刊论文、预印本、会议论文、学位论文、补充材料、数据集、扫描件，可含重复下载、历史版本、别名、管理员版本说明与不可读文件）。
任务是在这批**真实文件**上完成多文件检索、带来源引用的问答、证据回链与不确定性提示：每个关键论断落到具体文件、具体版本、具体段落；没有依据的问题敢说“没有”并说明缺什么；别人拿着产物能复跑核对。
输出契约以 `case.json` 的 `output_contract.fields` 为准；默认包含 `inventory / knowledge_base / search_scope / retrieval / answers / citations / gaps / confidence_summary / manifest / version_groups / operations / failures / report` 与 `claims / uncertainties / changelog`。

## 六条硬纪律

1. **输入只读、输出只增**：对 `/input` 只读，不移动、不删除、不覆盖任何文件；全部产物写 `/app/output`（中间件写 `/app/work`），`operations` 如实标注 `read-only` 与 `write-work`。
2. **引文必须逐字**：`claims[].quote` 只能是源文件文本的连续子串，`locator` 给出 `unit_id/para_no/line_start/line_end/char_start/char_end`，并带源文件 `sha256`；引文由程序切片生成，不手写、不改写、不拼接。
3. **不编造元数据**：标题、作者、年份、期刊、DOI 只取文件内嵌信息（YAML frontmatter、`Key: value` 行、PDF Info、Office `docProps/core.xml`、文件名兜底）或控制文件；缺失留空并按模板降级（`unknown/nd/nodoi/unsorted`），每条带 `source` 与 `quote`。
4. **证据不足就弃答、冲突就并列**：最佳单元覆盖查询实词权重 < 0.55（列表题按文档覆盖 < 0.60；第 2 条起佐证 < 0.50）一律 `insufficient_evidence`，不凑数；数值型问题多来源数值不一致时 `status=conflict`，并列原文不做取舍；每条缺口写进 `gaps`。
5. **版本组只认保留件**：同 sha256 判 `exact_duplicate`，同 DOI/标题+作者+年份（±1）/别名判同组，按阶段词（正式版 > 会议 > 录用 > 修订 > 预印本 > 草稿）+ 管理员注记（保留 +3 / 作废 −3）+ 版本号 + 元数据完整度打分，每组恰留 1 份 `keep`；检索按组去重、keep 优先，引用旧版/重复件必须降置信并注明保留件。
6. **退出码恒 0、结论看 JSON**：所有脚本 `run_safe` 捕获异常与参数错误；完成度看 `result.json` 的 `status`（complete/partial）与 `verify.json` 的 `verdict`，绝不伪造 PASS。

## 运行环境

- 只有 `python3`（3.12+ 标准库），无第三方包、无网络；工作目录 `/app/work`，产物目录 `/app/output`；预算 64 请求 / 900 秒。
- 脚本定位用校验式（禁止裸 `find | head`）：

```bash
SK=/skills/weekly-skill/scripts
[ -f "$SK/scan.py" ] || SK="$(dirname "$(find /skills /app -maxdepth 6 -type f -name scan.py 2>/dev/null | head -1)")"
[ -f "$SK/scan.py" ] && echo "OK $SK" || echo "MISSING"
```

## 执行流程（五步，按顺序）

每步失败都继续下一步；最后必看 `verify.json`。全部命令只依赖 `$SK` 与约定的 `/input`、`/app/work`、`/app/output`。

### Step 0 盘点与建骨架 `scan.py`

```bash
python3 "$SK/scan.py" --case /input/case.json --input-root /input \
  --out /app/output/result.json --work-dir /app/work --out-dir /app/output
```

- 先写全契约字段骨架，再遍历 `/input` 记录每个文件的 `doc_id/rel_path/sha256/size/mtime/format/text_status/encoding/文本`；格式按魔数探测（`pdf/docx/xlsx/pptx/zip/sqlite/image/text/binary/empty`），文本按 BOM→UTF-16→UTF-8→GB18030→Big5→latin-1 依次解码。
- 元数据抽取：YAML frontmatter、`Key: value`（含中文标签行）、别名句（`别名/曾用标题/formerly/aka`）、DOI 正则、H1 标题、PDF Info/文本层、Office `docProps/core.xml`、文件名年份与版本兜底，每条写 `{value, source, quote}`。
- 控件读取：`naming_template / categories / tag_vocabulary / version_order`，以及 `requests/searches/questions/queries/tasks/...`（含 `id/action/year/filters`，`case.json` 优先，`task.md` 兜底）。
- 产出 `/app/work/scan.json`、`/app/output/raw_snapshot.json`，并填 `result.inventory`；看 stdout 的 `n_files/n_requests/warnings` 判断是否漏读。

### Step 1 分类、标签与命名 `classify.py`

```bash
python3 "$SK/classify.py" --case /input/case.json --input-root /input \
  --work-dir /app/work --out-dir /app/output --out /app/output/result.json
```

- 类型枚举 `journal-article / preprint / conference-paper / thesis / supplement / dataset / erratum / report / scan / other`；顺序：显式类型字段 → 无文本层/加密 → 文件名/标题关键词 → 正文关键词 → DOI+期刊 → `other`。
- 主题按 `categories` 关键词命中（无词表则不分类）；标签 = 显式 keywords + 受控词表同义合并 + `type:`/`topic:` 前缀，去重封顶 8 个；命名按 `naming_template` 渲染，缺失降级 `unknown/nd/nodoi`。
- 产出 `/app/work/classify.json` 与 `result.classification / tags / naming`（每份带 `reasons` 与 `evidence`）。

### Step 2 去重与版本关系 `versions.py`

```bash
python3 "$SK/versions.py" --work-dir /app/work --out-dir /app/output --out /app/output/result.json
```

- 并查集归组：① sha256 相同；② DOI 相同（排除勘误/补充材料）；③ 标题或别名归一化 key + 第一作者姓 + 年份 ±1；④ 别名指向组内其他成员标题。
- 组内打分见硬纪律 5；文件名像重复下载副本（`xxx (1)`、`副本`、`copy`）扣 0.5，避免同内容副本被选为 keep；角色 `keep / exact_duplicate / superseded_version`，组依据写 `basis`（如 `sha256+doi+title-author-year`）与 `confidence`。
- 产出 `/app/work/versions.json` 与 `result.version_groups / doc_role`。

### Step 3 建知识库、检索、带引文作答与报告 `qa.py`

```bash
python3 "$SK/qa.py" --case /input/case.json --input-root /input \
  --work-dir /app/work --out-dir /app/output --out /app/output/result.json
```

- 切分：按空行切段落，超过 700 字符的段落按句切分为多个单元；每单元记 `unit_id/doc_id/para_no/line_start/line_end/char_start/char_end/text`，不可读或空文件进 `unreadable`。
- 索引：英文小写词（去停用词、轻量去复数）+ 中文 bigram（按停用字切段）；BM25（k1=1.4, b=0.6）+ 题名/别名/关键词/标签命中加权 0.35×idf；`kb.json` 写 `sha256` 指纹，`kb_index.json` 同源。
- 作答：请求分 `search / index / recovery`；`search` 检测题型（list/yesno/numeric/compare/factoid），支持 `year/years/author/type/doc_tag/topic/role/format/doc_id/filters` 过滤；按组去重 keep 优先，每条 claim 用最高分句子作逐字引文并给坐标；数值型多来源不一致判 `conflict`；无依据判 `insufficient_evidence` 并在 `gaps` 写 `no_evidence`（含实词/未登录词/最佳覆盖）；不可读文件文件名命中时追加 `unreadable_source` 缺口。
- 产出 `/app/output/answers.json`、`kb_index.json`、`report.md`（6 节：盘点+统计行/检索方法/逐题问答/版本处置/不可读与不确定性/复现），填 `result` 明细并按 `output_contract` 字段名映射顶层契约字段；`status=complete` 需请求全覆盖且建库成功。

### Step 4 独立机检与定稿 `verify.py`

```bash
python3 "$SK/verify.py" --result /app/output/result.json --case /input/case.json \
  --input-root /input --work-dir /app/work --out-dir /app/output
```

- 16 项独立检查（V01–V16，代码不引用 qa.py 内部函数）：契约字段齐全非空；状态与结构；输入守恒（独立重遍历 `/input` 比 sha256）；知识库指纹重算与 kb_index 一致；引文逐字性与源文件 sha256；段落/行号/字符区间坐标；引文—回答—引用清单一致；请求覆盖与状态；弃答诚实性与作答门槛；数值冲突；版本与去重处置；检索命中真实；报告计数与引文落盘；元数据绑定与只读快照；不确定性登记；不可读文件缺口提示。
- 写 `verify.json`（`verdict/n_checks/n_pass/n_fail/checks`）与 `result.verification`；`FAIL` 时 `status` 降为 `partial` 并登记 `U-verify-fail`，保留逐项问题。

## 收尾自检（交付前逐条过）

1. `/app/output/result.json` 可解析，含 `case_id/status/result/claims/uncertainties/changelog` 与 `output_contract` 全部字段且非空。
2. `/app/output/verify.json` 的 `verdict=PASS`（16/16）；若 FAIL 或 `status=partial`，`uncertainties` 有因有果，不伪造通过。
3. 输入目录未被改动（V03/V14 守恒）；每条 `claims[]` 的 `quote` 能在 `source_rel` 原文按 `char_start:char_end` 切出，`sha256` 一致。
4. 每条请求有 `answer_id/status/answer_text`：`answered` 有引文，`conflict` 并列来源且带 `conflict` 缺口，`insufficient_evidence` 无引文且有 `no_evidence/no_query_terms/unreadable_source` 等缺口。
5. `report.md` 首节“统计：”行与产物计数一致，逐题含 `### <QID>`、每条引文含 `[Cxxx]` 与全文引文。
6. 不可读文件、重复件、旧版、未解决项均在 `failures` 与 `uncertainties` 登记。

## 失败与降级

- 全部入口 `run_safe`：异常/坏参数 exit 0，已落盘骨架与产物保留；`case.json` 缺失时 `case_id` 回退目录名、`status=partial`，继续扫描。
- 加密 PDF / 无文本层扫描件 / 空文件 / 坏 ZIP：不中断，标 `text_status` 与 `flags`，进 `kb.unreadable` 与 `failures.unreadable`，检索跳过并在命中文件名时给 `unreadable_source` 缺口。
- 问题无实词 → `insufficient_evidence` + `no_query_terms`；问题无依据 → `insufficient_evidence` + `no_evidence`（写明未登录词与最佳覆盖）；不硬答、不编造。
- 无 `categories`/`naming_template`/`requests`：分别降级为 `{type}/{year}`、`{author}-{year}-{shorttitle}`、空答案并登记；无 requests 时 `answers=[]` 仍算通过。
- 前序产物缺失（无 scan/classify/versions）：后续脚本只保留骨架并登记 `U-qa-noscan`，不崩溃；verify 对残缺结果如实 FAIL 但 exit 0。
