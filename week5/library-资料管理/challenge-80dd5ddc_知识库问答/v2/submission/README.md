# library-qa（科研知识库问答）— README

纯 Python 3 标准库的带来源引用问答技能：只读盘点真实文件 → 分类/标签/命名 → 哈希与版本归组去重 → 段落级知识库 + BM25 检索 → 逐字引文与坐标回链 → 弃答与数值冲突 → 报告与 16 项独立机检。
面向 `/input/case.json` + `task.md` + 一批真实科研资料文件的固定案例运行方式，`SKILL.md` 108 行，6 个脚本。

## 生态十项

1. **依赖**：仅 `python3`（3.12+ 标准库：`json/os/re/hashlib/collections/datetime/shutil/unittest` 等）；零第三方包、零网络、零 node、零外部命令。
2. **安装**：把 `submission/` 放到 `/skills/weekly-skill`（评测器默认落点）；无需 pip、无需编译。脚本定位用校验式（`[ -f "$SK/scan.py" ]`），找不到时回退 `find` 第一命中并校验。
3. **输入输出**：输入 `/input/case.json`、`task.md` 与资料文件（文本/Markdown/YAML、PDF、DOCX/XLSX/PPTX、ZIP、SQLite、图片、空文件均可记账）；输出 `/app/output/result.json`（顶层 18 个契约字段 + `result` 明细 + `claims/uncertainties/changelog`）、`kb_index.json`、`answers.json`、`report.md`、`verify.json`、`raw_snapshot.json`；中间件 `/app/work/{scan,classify,versions,kb}.json`。输入文件只读，不移动、不删除、不覆盖。
4. **目标用户**：需要在混杂资料库里做多文件检索、带来源引用问答、证据回链与不确定性提示的研究生/科研助理/资料管理员，以及要复核「引文能不能回到原文哪一段、库里有依据才答、没依据敢说没有」的评审者。不负责改写原文、翻译、润色与文献发现。
5. **验收**：`verify.py` 16 项独立机检（V01–V16），`verdict=PASS` 且 `status=complete` 为交付标准。关键判据：契约字段非空；`status` 与结构完整；重新遍历 `/input` 清单守恒；知识库指纹重算与 `kb_index` 一致；引文逐字且 `char_start:char_end` 切片相等、源文件 sha256 一致；段落/行号/单元坐标自洽；引文—回答—`citations` 三处一致；请求全覆盖且状态合法；弃答必须无引文且有缺口、作答必须过覆盖门槛；数值冲突必并列；版本与去重处置自洽且不重复引用同组；索引命中真实；报告计数一致；元数据绑定与只读快照；不确定性登记；不可读文件缺口提示。
6. **FAQ**
   - 引文是怎么保证不编造的？→ `claims[].quote` 由程序从源文件文本切片生成（不是手写），同时给 `char_start/char_end/line_start/line_end/para_no/unit_id`；`verify` 独立重新读取磁盘文件逐字比对。
   - 为什么有些问题直接说“没有”？→ 最佳单元覆盖查询实词权重 < 0.55（列表题按文档覆盖 < 0.60；第 2 条起佐证 < 0.50）不硬答，判 `insufficient_evidence` 并在 `gaps` 写明未登录词（`oov_terms`）、最佳覆盖与已检查单位数；库中完全没有依据的问题（如问不存在的临床试验）自带 `no_evidence`。
   - 同一问题两处数字不一样怎么办？→ 数值型问题多来源数值集合不同 → `status=conflict`，并列两条原文、不取舍，并在 `gaps` 写 `conflict`，不给 `high` 置信。
   - 重复件和旧版怎么处理？→ 同 sha256 判 `exact_duplicate`，同 DOI/标题+作者+年份（±1）/别名判同组 `superseded_version`；每组恰留 1 份 `keep`（阶段词+管理员注记+版本号+元数据完整度−副本名罚分）；检索按组去重 keep 优先，引用旧版必须降置信并注明保留件。
   - 扫描件/空文件怎么办？→ 不 OCR、不中断：记 `format/text_status`，进 `kb.unreadable` 与 `failures.unreadable`，进 `uncertainties`，查询词命中其文件名时 `gaps` 追加 `unreadable_source`。
   - 会不会改动输入？→ 不会：全程只读，`operations` 只允许 `read-only` 与 `write-work`（写 `/app/work` 与 `/app/output`），`verify` 的 V03/V14 独立重遍历重算 sha256 证明守恒。
   - 找不到规则词表？→ `categories`/`naming_template`/`requests` 都可选，缺失按 `{type}/{year}`、`{author}-{year}-{shorttitle}`、空答案降级并登记。
7. **限制**：不做 OCR；抽取式作答（`quote` 必为原文子串，不生成原文没有的总结、推断与跨语言翻译）；数值冲突基于数值字面比较（不换算量纲）；词项为英文词 + 中文 bigram，无词干化/同义词（语义近义改写可能低于门槛而弃答，属保守取舍）；版本归组为确定性规则 + 启发式打分；`index`/`recovery` 请求在只读约束下只生成统计与声明；`index`/`recovery` 在 64 请求 / 900 秒预算内是常量耗时。
8. **失败处理**：全部脚本入口 `run_safe`，异常/参数错误一律 exit 0；`case.json` 缺失 → `case_id` 回退目录名、`status=partial` 并继续；前序产物缺失 → 后续脚本只落骨架并登记 `U-qa-noscan`；verify 失败如实写 `U-verify-fail` 并把 `status` 降为 `partial`，不伪造通过。
9. **复用**：`resources/result-schema.md`（产物清单、kb.json 结构、切分/坐标/指纹规则、BM25 打分、阈值表、状态表、题型识别、claim 结构、版本打分表、契约映射、V01–V16、限制）可直接搬到其他带引用问答题；`scripts/common.py` 的骨架/契约映射/`run_safe`、`scan.py` 的多编码解码与元数据抽取、`versions.py` 的并查集归组与阶段打分、`qa.py` 的段落切分/BM25/逐字引文切片、`verify.py` 的独立重遍历与引文回证均可单独复用。
10. **版本**：v2（week5，2026-12-25），由 v1（attempt 141363，61.0 分 partial；通用 5 方面审稿模板，不解析真实文件、不建知识库、不给引文坐标）推倒重写：新 SKILL + 5 个新脚本，加入只读扫描、版本归组、段落级知识库、BM25 检索、逐字引文与定位坐标、弃答与数值冲突、16 项独立机检。Python 3.13 本地实测；仅依赖标准库 API，3.12 兼容。

## 最小自检清单（逐条实测 exit 0）

以下 4 条在 `submission/` 目录下（Git Bash，Python 3.13，Windows）实测通过，输出分别为 `OK-1`、`OK-2 16 / 16`、`OK-3`、`OK-4 18 fields`：

```bash
# OK-1：语法检查（6 个脚本全部编译通过）
python3 -m py_compile scripts/*.py && echo OK-1

# OK-2：示例输入五步全链 → 机检 verdict=PASS（16/16）
OUT=./_selfcheck && rm -rf "$OUT" && mkdir -p "$OUT"
python3 scripts/scan.py     --case examples/input/case.json --input-root examples/input --out "$OUT/result.json" --work-dir "$OUT/work" --out-dir "$OUT"
python3 scripts/classify.py --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT" --out "$OUT/result.json"
python3 scripts/versions.py --work-dir "$OUT/work" --out-dir "$OUT" --out "$OUT/result.json"
python3 scripts/qa.py       --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT" --out "$OUT/result.json"
python3 scripts/verify.py   --result "$OUT/result.json" --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT"
python3 -c "import json;v=json.load(open('$OUT/verify.json',encoding='utf-8'));assert v['verdict']=='PASS' and v['n_pass']==v['n_checks'];print('OK-2',v['n_pass'],'/',v['n_checks'])"

# OK-3：复跑 qa+verify 指纹不变且仍 PASS（输出确定性）
S1=$(python3 -c "import json;print(json.load(open('$OUT/kb_index.json',encoding='utf-8'))['sha256'])")
python3 scripts/qa.py     --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT" --out "$OUT/result.json" >/dev/null
python3 scripts/verify.py --result "$OUT/result.json" --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT" >/dev/null
python3 -c "import json;k=json.load(open('$OUT/kb_index.json',encoding='utf-8'));v=json.load(open('$OUT/verify.json',encoding='utf-8'));assert k['sha256']=='$S1' and k['n_units']==33 and v['verdict']=='PASS';print('OK-3')"

# OK-4：示例产物契约字段齐全（18 个顶层字段均非 null）
python3 -c "import json;r=json.load(open('examples/output/example-result.json',encoding='utf-8'));ks=r['output_contract_fields'];assert all(r.get(k) is not None for k in ks);print('OK-4',len(ks),'fields')"
```

## 目录

```
submission/
├── SKILL.md                      # 主技能说明（108 行）
├── README.md                     # 本文件（生态十项 + 自检清单）
├── SUBMISSION.md                 # 好任务 / 好作品 / 好效果
├── worklog.md                    # 变更记录与实测数字
├── GITHUB_URL.txt                # 归档链接
├── scripts/                      # 6 个纯标准库脚本
│   ├── common.py                 # 骨架/契约字段映射/sha256/run_safe/截断
│   ├── scan.py                   # Step0 只读盘点、解码、格式探测、元数据与控件抽取
│   ├── classify.py               # Step1 类型/主题分类、标签归一、命名模板、目录规则
│   ├── versions.py               # Step2 并查集归组、阶段打分、keep/duplicate/superseded
│   ├── qa.py                     # Step3 段落知识库、BM25 检索、逐字引文回链、弃答/冲突、报告与契约填充
│   └── verify.py                 # Step4 16 项独立机检与定稿
├── resources/
│   ├── result-schema.md          # 结构、切分与坐标、BM25、阈值表、状态表、题型、claim、版本打分、契约映射、V01–V16、限制
│   ├── naming-templates.json     # 5 套命名模板与降级约定（可选参考）
│   └── tag-vocabulary.template.json # 受控词表/分类词表模板（可选参考）
└── examples/
    ├── README.md
    ├── input/                    # 9 份合成资料 + case.json + task.md
    └── output/                   # 实跑产物：example-result.json、verify.json、report.md、answers.json、kb_index.json、raw_snapshot.json
```

## 实测摘要（本地合成夹具，Python 3.13 / Windows）

- `_meta/selftest.py`：6 个场景、56 条断言全部通过——示例 9 文档全链（16 项机检 PASS，12 条引文逐字且坐标切片相等）；篡改引文 → V05 FAIL 且 `status=partial` + `U-verify-fail`；篡改 `char_start`/`line_start` → V05/V06 FAIL；把弃答题改成 `answered` → V08/V09 FAIL；缺 scan → `U-qa-noscan` + `partial` 且 verify 不崩；坏参数/空输入目录 exit 0；边界语料（空白文件、无实词问题、无依据问题、唯一数值作答）；40 文档 × 10 段落 + 22 请求全链约 2.1 秒。
- 示例链：五步退出码全 0，`verify=16/16 PASS`，`status=complete`，产物即 `examples/output`（五步全链约 2.3 秒）。
- 硬指标：`SKILL.md` 108 行（≤120）；脚本 6 个（≤8）；包内均为 UTF-8 文本文件，无二进制文档、无凭证、无 symlink。
