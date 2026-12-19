# 学术文献翻译 Skill 使用说明（academic-paper-translate v2）

面向科研论文的中英翻译任务：输入 `/input/case.json` + `task.md` + 论文 PDF/文本，产出**段落级双语对照** `bilingual.md`、**锁定术语表** `glossary.csv`、**复核报告** `verification.md` 与**契约驱动的** `result.json`。设计目标对应题面四问：术语稳、段落全、关系准、可核验。

## 1. 文件清单

| 路径 | 作用 |
|---|---|
| `SKILL.md` | Skill 本体：强制执行协议、七步流程、14 项校验表、异常与降级表 |
| `scripts/build_skeleton.py` | Step0 落骨架：读 output_contract（dict/list/别名）写 result.json + ledger/marker |
| `scripts/pdf_text.py` | PDF 文字层提取库（ToUnicode CMap、Flate/LZW/ASCII85、Tm/Td 坐标） |
| `scripts/segment_units.py` | Step1 分段：页/栏/页眉页脚清洗、双栏重排、P/F/T/E/R 单元、跨页合并 |
| `scripts/glossary_tool.py` | Step2/3 术语：`candidates` 抽候选、`lock` 规范化体检、`audit` 生成分批翻译任务单 |
| `scripts/protect_fill.py` | Step3/4 `protect` 占位符保护、`restore` 回填+双语组装+契约字段补齐 |
| `scripts/verify_check.py` | Step5 14 项独立复算校验（C1–C14、gates、ablate、emit） |
| `scripts/gain_probe.py` | Step6 增益证据：正常/退化双跑 + 11 类污染 + 3 个边界用例 |
| `resources/terminology-template.csv` | 术语表模板（含禁用变体列） |
| `resources/segment-map-template.csv` | 分段映射模板 |
| `resources/checklist.md` | 人工复核清单 |
| `resources/result-template.json` | result.json 结构示例 |
| `examples/` | 实跑示例：case、result（本包合成 2 页 PDF 实跑，标注示意）、README |
| `README.md` / `SUBMISSION.md` / `worklog.md` | 说明 / 提交说明 / 开发轨迹 |

## 2. 环境与调用

- 纯 Python 3 标准库，无第三方依赖。
- 平台把本包装到 `/skills/weekly-skill`（或任意目录）；下面把脚本目录记为 `<skills>/scripts`。
- 一次完整任务按 SKILL.md 第 4 节七步执行（命令均可直接复制），确定性步骤 0 模型请求，模型只做「定术语 + 分批翻译」两件事。
- 产物在 `/app/output`：`result.json`、`bilingual.md`、`glossary.csv`、`verification.md`；中间件在 `/app/work`。
- 退出码恒 0，判据看输出的 JSON 摘要与 `result.json` 的 `validator_verdict`。

## 3. 双语对照文件格式约定

```
### P003 | p1c1p3 | paragraph
SRC: We study sulfide solid-state electrolyte coatings ...
TGT: 我们研究用于锂电池的硫化物固态电解质涂层。……
NOTE: solid-state electrolyte→固态电解质；coating→涂层
```

- 标题行 `unit_id | location | kind`；`location` 为 `p<页>c<栏>p<页内序>`，跨页合并段为区间 `p1c1p5-p2c1p1`。
- 类型：`title/section/abstract/paragraph/figure_caption/table_caption/equation/reference`。`equation/reference` 原样保留不翻译（TGT=SRC）。
- 标记语义：`[!UNCLEAR: 原因]` 译不准、`[!UNTRANSLATED: 原因]` 未译、`[指代: xxx]` 指代消解说明；三者都必须在 `result.uncertainty` 按 unit_id 登记（verify C11）。

## 4. 脚本命令行速查

```bash
S=<skills>/scripts
python3 $S/build_skeleton.py --case /input/case.json --input-root /input --out /app/output/result.json --work-dir /app/work
python3 $S/segment_units.py --input-root /input --work-dir /app/work
python3 $S/glossary_tool.py candidates --units /app/work/units.json --out /app/work/glossary_candidates.csv
python3 $S/glossary_tool.py lock --glossary /app/work/glossary.csv --units /app/work/units.json \
        --out /app/output/glossary.csv --report /app/work/glossary_lock_report.json
python3 $S/protect_fill.py protect --units /app/work/units.json --out /app/work/units_protected.json --map /app/work/protect_map.json
python3 $S/glossary_tool.py audit --glossary /app/output/glossary.csv --units /app/work/units.json \
        --protected /app/work/units_protected.json --out /app/work/prompt_batches.json
# 模型按 prompt_batches.json 写 /app/work/draft.json：{"P003": {"tgt": "...⟪N01⟫...", "note": "..."}}
python3 $S/protect_fill.py restore --draft /app/work/draft.json --units /app/work/units.json \
        --map /app/work/protect_map.json --glossary /app/output/glossary.csv \
        --out /app/output/bilingual.md --report /app/work/restore_report.json --result /app/output/result.json
python3 $S/verify_check.py --result /app/output/result.json --units /app/work/units.json \
        --bilingual /app/output/bilingual.md --glossary /app/output/glossary.csv --case /input/case.json \
        --protected /app/work/units_protected.json --out-dir /app/output --emit-into
python3 $S/gain_probe.py --result /app/output/result.json --units /app/work/units.json \
        --bilingual /app/output/bilingual.md --glossary /app/output/glossary.csv --case /input/case.json \
        --protected /app/work/units_protected.json --out-dir /app/output --emit-into
```

## 5. 本机实测（v2 自测表）

| 编号 | 场景 | 实测结果 |
|---|---|---|
| S1 | 合成 2 页文本层 PDF 分段 | 27 单元：title 1 / section 6 / paragraph 14 / figure_caption 2 / table_caption 1 / equation 1 / reference 2；hf_removed=4；chars=1028 |
| S2 | 术语 candidates → lock | 候选 7 条；手写 5 条术语 lock：locked 4 / pending 1，errors=[] conflicts=[] ok=true |
| S3 | protect | 占位符 3（仅纯数值行 P014–P016 被掩码）；`1. Introduction` 不再被掩、`Figure 1.` 编号前缀保留、`References` 下 `[1]` 不掩 |
| S4 | audit | 6 批，to_translate 24，keep_as_is 3，locked 4 / pending 1 |
| S5 | restore（24 段中文草稿） | 27 块双语；占位符回填 3/3；missing 0；unclear 0；status=success；契约 5 字段补齐：translated_units=24、glossary/bilingual_md 路径、verification 字典、status |
| S6 | verify_check | **PASS，14/14 applied，gates 六门全 true**，数字 30/30、引用 2/2、锁定术语 11 处、占位符残留 0 |
| S7 | gain_probe | normal PASS(14) / degraded PASS(3)，delta_checks_executed=11；**污染 11/11 正常抓到，退化漏检 10/11**（C1 契约在退化模式仍生效，属预期）；边界 3/3（参考文献原样含术语 PASS、否定缺失 C10 FAIL、否定保留 PASS） |
| S8 | 纯文本输入 + 列表契约 | 9 单元；契约 `["bilingual_md","glossary","translated_units","verification","status"]` 全补齐；verify PASS 14/14；gain 污染 11/11、边界 3/3 |
| S9 | 无文字层 PDF（空内容流） | chars=0 → text_source=none、units=0；restore → status=failed + status_reason=no_text_layer + uncertainty.no_text_layer；verify PASS 12/14 applied（C4/C5 无对象跳过）；不编造译文 |
| S10 | 标记诚实性 | 译文加 `[指代: …] [!UNCLEAR: …]` 未登记 → verify FAIL（C11）；登记到 uncertainty 后 → PASS 14/14，status=partial |

## 6. v1 → v2 诊断与改动

| 维度 | v1（历史提交 141599=77.67，场最高 85） | v2（本包） |
|---|---|---|
| 脚本数 | 1 个 `verify_alignment.py`（只校验外部手写产物） | **7 个**：build_skeleton / pdf_text / segment_units / glossary_tool / protect_fill / verify_check / gain_probe |
| 文本→分段 | SKILL 里口述，依赖平台 pdf-text-tool，无确定性分段器 | `pdf_text.py` + `segment_units.py`：逐页 `/Contents`+CMap、页眉页脚清洗、双栏重排、P/F/T/E/R 编号与跨页合并（0 模型请求） |
| 术语 | 模型自由写 glossary，约束只写在提示 | 候选自动抽取 → `lock` 规范化体检（冲突/空译名/变体含译名报错）→ `audit` 注入「term_en => term_zh [禁用: variant]」→ verify C5 独立复算锁定执行 |
| 占位符 | 规则在 SKILL 里，靠模型自觉替换与回填 | `protect` 确定性掩码（引用/交叉引用/数字单位；equation/reference/title/section 不掩；caption 保留编号前缀）+ `restore` 回填、缺占位符标 `[!UNCLEAR]`、未登记占位符清除并计数 |
| 校验 | 5 类粗检，退出码 1/0，无 ablate、无 self_check/gates | **C1–C14 独立复算**（含 C10 否定/限定、C11 标记登记、C12 stats 复算、C13 status+verification 自洽、C14 产物齐备）；`analyze(..., ablate)`；gates 六门；写 verification.md/verify_check.json；`--emit-into` |
| 契约字段 | `REQUIRED_RESULT_FIELDS` 硬编码顶层字段 | 读 case.json output_contract（dict/list/别名），restore 按字段名语义自动补齐并保留未知键结构化对象 |
| 增益证据 | 无 | `gain_probe` 正常/退化双跑 + 11 类污染反例 + 3 边界用例，写 `result.gain_evidence` |
| 资源/示例 | 有模板，无实跑示例 | 保留 4 份资源 + `examples/` 实跑 case/result（含完整 14 项 self_check 与 gain_evidence） |
| 提交材料 | 缺 SUBMISSION.md | 新增 SUBMISSION.md（好任务/好作品/好效果） |

## 7. 边界与限制

- 不替代专业人工译审；术语译名由模型决定，脚本只保证「一旦锁定即全篇一致」。
- 双栏判定针对规则版式（≥6 行、左右各 ≥3、中缝分明）；单栏与图文混排按单栏顺序处理。
- 扫描件/纯图片 PDF 不 OCR：标 `no_text_layer` 并交付 failed 状态；平台有 ocr-tool 时可先 OCR 成文本再运行本包。
- 公式行与参考文献原样保留（不翻译、不改编号）；行内公式/特殊符号保留在正文中不拆分。
- 分段、占位符与校验为确定性规则，不保证覆盖排版异常（如竖排、多栏嵌套表注）。
