---
name: library-organizer
description: 面向科研文献与资料库的归档整理技能。只读扫描 /input 下真实文件（文本、PDF、DOCX/XLSX/PPTX、图片、ZIP、SQLite 等），抽取可证元数据与别名，按受控类型表分类、生成归一化标签、套命名模板重命名，用 sha256/DOI/标题+作者+年份/别名归组去重并区分预印本与正式版，把整理结果**真实复制**到 /app/output/library 并保留操作日志与回滚能力，重建 SQLite 索引并回答检索/索引/恢复请求，最后做 14 项独立机检。不修改或删除输入文件，不编造缺失元数据。
---

# 文献与资料自动分类（library-organizer）

## 何时使用

运行期输入为 `/input/case.json` 与 `/input/task.md`，以及 `/input` 下的一批真实资料文件（常见 9 份上下：期刊论文、预印本、会议论文、学位论文、补充材料、数据集、扫描件，可含同名不同版本、重复下载、别名与管理员版本说明）。
任务是把这批**真实文件**归入目录、打标签、改成规范文件名、识别重复与版本关系、完成批量整理并留下可回滚的操作记录与索引。
输出契约以 `case.json` 的 `output_contract.fields` 为准；默认包含 `inventory / classification / tags / naming / version_groups / operations / search_answers / failures / report` 与 `claims / uncertainties / changelog`。

## 六条硬纪律

1. **输入只读、输出只增**：对 `/input` 只读；所有整理结果以**复制**形式写入 `/app/output/library/`，绝不删除、移动或改写输入文件；同名冲突先备份到 `_archive`/`_journal/backup` 再覆盖。
2. **不编造元数据**：标题、作者、年份、期刊、DOI 只能来自文件内嵌信息（YAML frontmatter、`Key: value` 行、PDF Info/文本层、Office `docProps/core.xml`、文件名兜底）或 `case.json`/`task.md`；缺失就留空并按模板降级（`unknown`/`nd`/`nodoi`），每条元数据带 `source` 与 `quote`。
3. **先规则后猜测**：分类顺序为 显式类型字段 → 无文本层/加密 → 文件名与标题关键词 → 正文关键词 → DOI+期刊 → 兜底 `other`；每次判定写 `reasons`（规则名 + 命中证据）。
4. **保留版本证据**：同 sha256 判 `exact_duplicate`；同 DOI/标题+作者+年份（±1）/别名判同组，按阶段词（正式版 > 会议 > 录用 > 修订 > 预印本 > 草稿）与管理员注记（保留/作废）打分，每组恰留 1 份 `keep`，其余 `superseded_version` 归档，不删除；组依据合并写成 `sha256+doi+title-author-year`。
5. **可回滚、可复跑**：计划（plan）与执行分离，`_journal/journal.json` 逐条记录复制/覆盖/回滚；`--mode rollback` 可撤销最后一次 apply；重复 apply 幂等（0 复制）；索引从清单/SQLite 重建。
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

- 先写全契约字段骨架（`case_id/status/result/claims/uncertainties/changelog` + `output_contract` 全部字段），再遍历 `/input` 记录每个文件的 `doc_id/rel_path/sha256/size/mtime/format/text_status/encoding/文本`。
- 格式探测按魔数：`pdf / docx / xlsx / pptx / zip / sqlite / image / text / binary / empty`；文本解码依次尝试 BOM、UTF-16、UTF-8、GB18030、Big5、latin-1（乱码检测）。
- 元数据抽取：YAML frontmatter、`Key: value`（含中文标签行）、`META_KEYS` 字段映射（title/authors/year/journal/doi/type/version/version_note/keywords/abstract/alias 等）、别名句（`别名/曾用标题/formerly/aka`）、DOI 正则、H1 标题、PDF Info 与文本层首行、Office `docProps/core.xml`、文件名年份/版本兜底；每条写 `{value, source, quote}`。
- 控件读取：`naming_template`（含 `rename_template/rules.*`）、`categories/taxonomy`、`tag_vocabulary`、`version_order`，以及 `requests/searches/questions/queries/tasks/...`（`case.json` 优先，`task.md` 兜底）。
- 产出 `/app/work/scan.json`、`/app/output/raw_snapshot.json`，并填 `result.inventory / inventory_summary / controls_used`。看 stdout 的 `n_files/n_requests/warnings` 判断是否漏读。

### Step 1 分类、标签与命名 `classify.py`

```bash
python3 "$SK/classify.py" --case /input/case.json --input-root /input \
  --work-dir /app/work --out-dir /app/output --out /app/output/result.json
```

- 类型枚举：`journal-article / preprint / conference-paper / thesis / supplement / dataset / erratum / report / scan / other`，支持中英文别名与规则表（见 `resources/result-schema.md`）。
- 主题：按 `categories` 的关键词命中（无词表则不分类）；标签 = 显式 keywords + 受控词表同义合并 + `type:` / `topic:` 前缀，去重后封顶 8 个。
- 命名：按 `naming_template` 占位符 `{author}{authors}{year}{title}{shorttitle}{venue}{journal}{doi}{version}{type}{topic}{id}{ext}{stem}` 渲染，缺失降级为 `unknown/nd/nodoi`，去非法字符、截断 120 字符、同名追加 `-2`。
- 目录：有 `categories` 用 `{topic}/{type}/{year}`，否则 `{type}/{year}`；无主题/年份归 `unsorted/other/unknown`。
- 产出 `/app/work/classify.json` 与 `result.classification / tags / naming`（每份含 `reasons` 与 `evidence`）。

### Step 2 去重与版本关系 `versions.py`

```bash
python3 "$SK/versions.py" --work-dir /app/work --out-dir /app/output --out /app/output/result.json
```

- 并查集归组依据：① sha256 相同；② DOI 相同（排除勘误/补充材料）；③ 标题或别名归一化 key + 第一作者姓 + 年份 ±1；④ 别名指向组内其他成员标题。
- 组内打分：阶段词（published 4.0 > camera-ready 3.8 > conference 3.5 > accepted 3.2 > revised 2.6 > preprint 1.5 > draft 1.0）、管理员注记（保留类 +3 / 作废类 −3）、版本号（0.3×n 上限 1.5）、元数据完整度（DOI/期刊/作者各 +0.15）；最高分留 `keep`（同分取版本号大、元数据全）。
- 角色：`keep` / `exact_duplicate`（同 sha）/ `superseded_version`；组写 `basis`（多依据用 `+` 连接）与 `confidence`（high/medium/low）。
- 产出 `/app/work/versions.json` 与 `result.version_groups / dedup_summary`。

### Step 3 整理、索引、问答与报告 `organize.py`

```bash
python3 "$SK/organize.py" --case /input/case.json --input-root /input \
  --work-dir /app/work --out-dir /app/output --out /app/output/result.json --mode all
```

- `--mode plan|apply|rollback|all`（默认 `all`）：`plan` 只出计划；`apply` 执行计划；`rollback` 撤销最后一次 apply；`all` = apply → 回滚演练 → re-apply → 第三次 apply 幂等复核 → 建索引 → 答请求 → 写报告。
- 落盘：`keep` → `library/<topic>/<type>/<year>/<new_name>`；`exact_duplicate` → `library/_archive/duplicates/`；`superseded_version` → `library/_archive/superseded/`；每份复制后复核 sha256，逐条写 `_journal/journal.json`；`out/plan.json`、`out/recovery.json`。
- 索引：`index.sqlite`（表 `documents` 18 列、`works`、`ops`）与 `index.json`，每次从清单**重建**。
- 请求：`case.json` 的 `requests/searches/questions/queries/tasks` 逐条回答，类型 `search`（分词含中文 bigram、字段加权打分、过滤器 `type/year/author/tag/topic/role/format`、无命中写 `gaps`）、`index`（重建统计）、`recovery`（回滚演练结果）；写 `out/answers.json` 与 `result.search_answers`。
- 报告与证据：`out/report.md`、`result.manifest / organization / index / recovery / failures / report`、`claims`、`uncertainties`、`changelog`；按 `output_contract` 字段名/说明关键词映射填充顶层契约字段（映射表见 `resources/result-schema.md`）。`status=complete` 需全部操作复核通过、索引 ok、回滚演练 ok，否则 `partial`。

### Step 4 独立机检与定稿 `verify.py`

```bash
python3 "$SK/verify.py" --result /app/output/result.json --case /input/case.json \
  --input-root /input --work-dir /app/work --out-dir /app/output
```

- 14 项独立检查（V01–V14）：契约字段非空；case_id 一致；status 与完成度一致；清单守恒（重遍历 `/input` 比 sha）；library 文件存在且 sha 一致；命名合法唯一无占位符；分类目录与角色一致；每组恰 1 个 keep 且重复件同 sha 在归档区；元数据可溯源（标题/DOI 能在原文、内嵌 core.xml/PDF、文件名或控制文件中找到）；幂等且与计划一致；回滚实测；索引独立查询一致；请求全答且命中真实文档；报告数字一致且 ≥200 字。
- 写 `verify.json`（`verdict/checks/n_passed/n_checks/failed`）与 `result.verification`；`FAIL` 时 `status` 降为 `partial` 并登记 `U-verify-fail`，保留失败项。

## 收尾自检（交付前逐条过）

1. `/app/output/result.json` 可解析，含 `case_id/status/result/claims/uncertainties/changelog` 与 `output_contract` 全部字段且非 `null`。
2. `/app/output/verify.json` 的 `verdict=PASS`（14/14）；若 FAIL 或 `status=partial`，`uncertainties` 有因有果，不伪造通过。
3. `/app/output/library/` 下文件数 = 输入文件数（全部为复制件），`_archive/duplicates|superseded` 与 `_journal/journal.json`、`recovery.json` 存在。
4. 输入目录未被改动（V04/V05 守恒），`manifest` 逐份列出 `doc_id/source_sha256/target/role/version_label/metadata`。
5. `search_answers` 覆盖全部请求；无命中请求有 `gaps`；`index.sqlite` 可打开且行数一致。
6. 缺失元数据/不可读文件/加密或扫描件/冲突覆盖均已在 `failures` 与 `uncertainties` 登记。

## 失败与降级

- 全部入口 `run_safe`：异常/坏参数 exit 0，已落盘骨架与产物保留；`case.json` 缺失时 `case_id` 回退目录名、`status=partial`，继续扫描。
- 加密 PDF / 无文本层扫描件 / 图片 / 空文件 / 坏 ZIP：不中断，标 `text_status` 与 `flags`，按 `scan` 或 `other` 降级分类，缺失字段不补造。
- 同名目标冲突：目标已存在且内容不同 → 备份到 `_journal/backup/` 再覆盖，并记 `conflicts`；`_unique_dest` 自动追加序号。
- 无 `categories`/`naming_template`/`requests`：分别降级为 `{type}/{year}`、`{author}-{year}-{shorttitle}`、空答案并登记；无 requests 时 `search_answers=[]` 仍算通过。
- 前序产物缺失（无 scan/classify/versions）：后续脚本只保留骨架并登记 `U-*-no*`，不崩溃。
