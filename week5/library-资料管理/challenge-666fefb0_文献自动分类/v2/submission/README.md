# library-organizer（文献与资料自动分类）— README

纯 Python 3 标准库的科研资料库归档整理技能：只读盘点真实文件 → 规则化分类/标签/命名 → 哈希与版本归组去重 → 真实复制整理并可回滚 → SQLite 索引与请求问答 → 14 项独立机检。
面向 `/input/case.json` + `task.md` + 一批真实资料文件的固定案例运行方式，`SKILL.md` 113 行，6 个脚本。

## 生态十项

1. **依赖**：仅 `python3`（3.12+ 标准库：`json/os/re/hashlib/sqlite3/zipfile/zlib/xml/csv/shutil` 等）；零第三方包、零网络、零 node、零外部命令。
2. **安装**：把 `submission/` 放到 `/skills/weekly-skill`（评测器默认落点）；无需 pip、无需编译。脚本定位用校验式（`[ -f "$SK/scan.py" ]`），找不到时回退 `find` 第一命中并校验。
3. **输入输出**：输入 `/input/case.json`、`task.md` 与资料文件（文本/Markdown/YAML、PDF、DOCX/XLSX/PPTX、ZIP、SQLite、图片、空文件、损坏文件均可记账）；输出 `/app/output/result.json`（顶层契约字段全部填充 + `result` 明细 + `claims/uncertainties/changelog`）、`library/`（真实整理后的复制件，含 `_archive/duplicates`、`_archive/superseded`）、`_journal/journal.json`、`recovery.json`、`plan.json`、`index.sqlite`、`index.json`、`answers.json`、`report.md`、`raw_snapshot.json`、`verify.json`；中间件 `/app/work/{scan,classify,versions,plan}.json`。
4. **目标用户**：需要把混杂的科研资料目录（期刊论文、预印本、会议论文、学位论文、补充材料、数据集、扫描件）整理成可检索资料库的研究生/科研助理/资料管理员，以及要复核「归到哪、依据是什么、能否回滚」的评审者。不负责单篇精读、翻译、润色与文献检索发现。
5. **验收**：`verify.py` 14 项独立机检（V01–V14），`verdict=PASS` 且 `status=complete` 为交付标准。关键判据：契约字段非空；重新遍历 `/input` 清单守恒；library 每份文件 sha 与源一致；命名合法唯一无占位符；每组恰 1 个 keep 且重复件在归档区；标题/DOI 可溯源不编造（能回到原文、docProps/core.xml、PDF Info、文件名或控制文件）；幂等（复跑 0 复制）；回滚实测；索引独立 sqlite 查询一致；请求全答且命中真实文档；报告计数一致。
6. **FAQ**
   - 为什么文件没有真被移动/删除？→ 设计如此：输入只读，所有整理结果都是复制到 `/app/output/library/`；`keep` 进类型目录，重复件/旧版进 `_archive/`，可整批回滚。
   - 元数据里出现空值/`unknown`/`nd`/`nodoi` 是错吗？→ 不是：源文件与控制文件里找不到该字段就不补造，按模板降级并在 `failures/unresolved` 与 `manifest.metadata` 里标明；每条非空元数据都有 `source` 与 `quote`。
   - 为什么同一篇论文的预印本和会议版被归到一组？→ 见 `version_groups[].basis`（例如 `sha256+doi+title-author-year`）与成员 `reasons`（阶段词分值、管理员注记 ±3、版本号、元数据完整度）；管理员写「以此为准/作废」会直接加减 3 分。
   - 扫描件/加密 PDF 怎么办？→ 不 OCR、不中断：标 `format=pdf/image`、`text_status=no_text_layer|encrypted`，按 `scan` 分类，无法提取的标题/作者/年份留空。
   - 检索没命中怎么办？→ 该条 `found=false`、`n_hits=0` 并在 `gaps` 写明原因（无匹配词/过滤器过严）；`search_answers` 仍逐条作答，不影响 V13。
   - 第二次运行会不会重复归档？→ 不会：目标 sha 相同则 `skipped_unchanged`；`--mode all` 第二次运行最终 `n_copied=0`，verify 仍 PASS。
   - 找不到规则词表？→ `categories`/`tag_vocabulary`/`naming_template` 都是可选的，缺省走 `{type}/{year}`、`{author}-{year}-{shorttitle}`、只保留显式 keywords。
7. **限制**：只做整理不做精读/翻译/检索发现；PDF 为轻量文本层解析（Info、zlib 流文本），不做 OCR；`.xls/.doc/.ppt` 旧二进制与 7z/rar 不解析，按 `binary` 记账；SQLite 只读表名清单；标题+作者+年份归组要求归一化标题 key 长度 ≥ 8；版本排序是启发式打分而非语义理解；不自动展开标签上下位关系。
8. **失败处理**：全部脚本入口 `run_safe`，异常/参数错误一律 exit 0；`case.json` 缺失 → `case_id` 回退目录名、`status=partial` 并继续扫描；前序产物缺失 → 后续脚本只保留骨架并登记 `U-*-noscan`；同名冲突且内容不同 → 先备份到 `_journal/backup/` 再覆盖并记 `conflicts`；verify 失败如实写 `U-verify-fail` 并把 `status` 降为 `partial`，不伪造通过。
9. **复用**：`resources/naming-templates.json`（5 套命名模板 + 占位符/降级/归档路径约定）、`resources/tag-vocabulary.template.json`（同义合并与上下位写法模板）、`resources/result-schema.md`（规则表、评分、索引表结构、V01–V14、契约映射）可直接搬到其他资料库整理题；`scan.py` 的解码/格式探测/PDF·OOXML 元数据抽取、`versions.py` 的并查集归组与阶段打分、`organize.py` 的可回滚 apply/rollback、`verify.py` 的独立重遍历与溯源检查均可单独复用。
10. **版本**：v2（week5，2026-12-25），由 v1（通用 5 方面审稿模板，不对真实文件做任何整理，attempt 141362 得 61.3333）推倒重写：新 SKILL + 6 个新脚本，加入真实复制整理、可回滚日志、版本归组、SQLite 索引与请求问答、14 项独立机检。Python 3.13 本地实测；仅依赖标准库 API，3.12 兼容。

## 最小自检清单（逐条实测 exit 0）

以下 4 条在 `submission/` 目录下（Git Bash，Python 3.13，Windows）实测通过，输出分别为 `OK-1`、`OK-2 14 / 14`、`OK-3`、`OK-4 14 fields`：

```bash
# OK-1：语法检查（6 个脚本全部编译通过）
python3 -m py_compile scripts/*.py && echo OK-1

# OK-2：示例输入五步全链 → 机检 verdict=PASS（14/14）
OUT=./_selfcheck && rm -rf "$OUT" && mkdir -p "$OUT"
python3 scripts/scan.py     --case examples/input/case.json --input-root examples/input --out "$OUT/result.json" --work-dir "$OUT/work" --out-dir "$OUT"
python3 scripts/classify.py --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT" --out "$OUT/result.json"
python3 scripts/versions.py --work-dir "$OUT/work" --out-dir "$OUT" --out "$OUT/result.json"
python3 scripts/organize.py --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT" --out "$OUT/result.json" --mode all
python3 scripts/verify.py   --result "$OUT/result.json" --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT"
python3 -c "import json;v=json.load(open('$OUT/verify.json',encoding='utf-8'));assert v['verdict']=='PASS' and v['n_passed']==v['n_checks'];print('OK-2',v['n_passed'],'/',v['n_checks'])"

# OK-3：幂等——再跑一次 organize --mode all，最后一次 apply 复制数为 0 且 verify 仍 PASS
python3 scripts/organize.py --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT" --out "$OUT/result.json" --mode all >/dev/null
python3 scripts/verify.py --result "$OUT/result.json" --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT" >/dev/null
python3 -c "import json;j=json.load(open('$OUT/_journal/journal.json',encoding='utf-8'));v=json.load(open('$OUT/verify.json',encoding='utf-8'));last=[r for r in j['runs'] if r.get('mode')=='apply'][-1];assert last.get('n_copied')==0 and v['verdict']=='PASS';print('OK-3')"

# OK-4：示例产物契约字段齐全（14 个顶层字段均非 null）
python3 -c "import json;r=json.load(open('examples/output/example-result.json',encoding='utf-8'));ks=['case_id','status','inventory','classification','tags','naming','version_groups','operations','search_answers','failures','report','claims','uncertainties','changelog'];assert all(r[k] is not None for k in ks);print('OK-4',len(ks),'fields')"
```

## 目录

```
submission/
├── SKILL.md                      # 主技能说明（113 行）
├── README.md                     # 本文件（生态十项 + 自检清单）
├── SUBMISSION.md                 # 好任务 / 好作品 / 好效果
├── worklog.md                    # 变更记录与实测数字
├── GITHUB_URL.txt                # 归档链接
├── scripts/                      # 6 个纯标准库脚本
│   ├── common.py                 # 骨架/契约字段映射/sha256/run_safe/截断
│   ├── scan.py                   # Step0 只读盘点、解码、格式探测、元数据与控件抽取
│   ├── classify.py               # Step1 类型/主题分类、标签归一、命名模板、目录规则
│   ├── versions.py               # Step2 并查集归组、阶段打分、keep/duplicate/superseded
│   ├── organize.py               # Step3 计划/复制/回滚/幂等/索引/问答/报告/契约填充
│   └── verify.py                 # Step4 14 项独立机检与定稿
├── resources/
│   ├── result-schema.md          # 结构、类型表、命名占位符、标签规则、版本打分、索引表、V01–V14、契约映射、限制
│   ├── naming-templates.json     # 5 套命名模板与降级/归档约定（可选参考）
│   └── tag-vocabulary.template.json # 受控词表/分类词表模板（可选参考）
└── examples/
    ├── README.md
    ├── input/                    # 9 份合成资料 + case.json + task.md
    └── output/                   # 实跑产物：example-result.json、verify.json、report.md、answers.json、plan.json、index.json、recovery.json、raw_snapshot.json
```

## 实测摘要（本地合成夹具，Python 3.13 / Windows）

- `_meta/selftest.py`：5 个场景、35 条断言全部通过——示例 9 文档全链（6 组：keep 6、重复 1、旧版 2；回滚演练移除 9/恢复 0/错误 0；再 apply 0 复制；手动 rollback 清空 library 后 re-apply 还原 9 份；无编造元数据）；二进制/异常格式（PDF 文本层、加密 PDF、无文本层 PDF、DOCX core 元数据、PNG 扫描件、空文件、坏 ZIP 全部不崩溃且 V09 溯源通过）；自定义规则（模板含 `{venue}/{doi}`、标签同义合并、无 DOI 的标题+作者+年份归组、别名跨文件归组，`n_multi_groups=2`）；降级（空目录、缺 case、缺 scan、坏参数、verify 如实 FAIL 全部 exit 0）；120 文档性能（全链 < 5 秒）。
- 示例链：五步退出码全 0，`verify=14/14 PASS`，`status=complete`，产物即 `examples/output`。
- 硬指标：`SKILL.md` 113 行（≤120）；脚本 6 个（≤8）；包内均为 UTF-8 文本文件，无二进制文档、无凭证、无 symlink。
