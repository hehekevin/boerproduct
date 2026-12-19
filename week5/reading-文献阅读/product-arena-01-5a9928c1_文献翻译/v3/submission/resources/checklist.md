# 译文核验清单（v3）

分三层：A 机械检查（脚本强制，`verify_alignment.py` C1–C11）、B 流程语义复核（Agent 自查，脚本无法判定）、C 最小运行清单（可复现命令）。

## A. 机械检查（脚本逐项输出 `{id,item,expected,applied,match,note}`）

| 编号 | 检查 | 不通过时怎么办 |
|---|---|---|
| C1 | 段号唯一；正文 P 连续无缺号；TGT 非空或标 `[!UNTRANSLATED]` | 回查原文补译缺号段；空段补译或按规标记 |
| C2 | 单元头 `id\|location\|kind` 齐备；SRC 非空（equation 可空）；单元数 > 0 | 补定位列/类型列；检查 `###` 头行格式 |
| C3 | locked 术语：SRC 含 `term_en` 的单元 TGT 必含 `term_zh`；禁用变体零命中 | 按术语表改译文，或把该术语降为 pending 并说明 |
| C4 | 术语表自洽：`term_en` 不重复；locked 有译名；变体≠译名；status ∈ locked/pending | 修 glossary.csv 对应行 |
| C5 | SRC 数字（小数/百分数/科学计数整数部分）逐段在 TGT 出现 | 原文数字逐个对照回填，禁止四舍五入 |
| C6 | SRC 数字后的单位符号（% °C mg/L mS/cm…）在 TGT 出现 | 单位符号原样保留，不改写不省略 |
| C7 | 交叉引用 Fig./Table/Eq./Section/Ref. 在 TGT 有对应标签（图/表/式/节/文献） | 补标签，编号与原文一致 |
| C8 | 否定（not/no/never/without/fail to…）与限定（only/at least/up to/about/may…）有中文对应 | 补否定/限定表述，人工确认无反向 |
| C9 | `⟪…⟫` 占位符残留（TGT 有而 SRC 无） | 回填占位符；回填失败原文照抄并标 `[!UNCLEAR]` |
| C10 | TGT 的 `[!UNCLEAR]`/`[!UNTRANSLATED]`/`[指代]` 已在 `result.uncertainty` 登记 | 在 uncertainty 增加对应 unit_id 条目 |
| C11 | result 契约齐全；case_id 一致；status 合法；stats 三计数与双语复算一致；verification 自述不虚报 | 按实测回填 stats；verification 布尔/计数与脚本一致（可 `--sync-booleans`） |

运行：`python3 scripts/verify_alignment.py --bilingual … --glossary … --result … [--case …] [--json] [--emit-into]`
退出码恒 0，看 `verdict`（pass/fail）与 `problems`；`--mode segment|glossary|numbers|placeholders|result` 可单组自查；`--ablate all` 仅用于机制消融自检。

## B. 流程语义复核（脚本不判定，人工/Agent 逐项确认并写入 verification.md）

1. 跨页跨栏合并段有区间定位，合并理由与句子边界一致。
2. 参考文献连续完整，无法解析者保留原文并标说明。
3. 缩写首次出现给出中文全称 + 英文全称 + 缩写，此后用法一致。
4. pending 术语首次出现括号保留英文，已登记 uncertainty。
5. 因果/让步连接词（because, therefore, however, although, despite）与原文逻辑一致。
6. 公式占位符回填后符号、下标、编号未被改写；文献引用标记（[12]、(Smith et al., 2020)）原样保留。
7. `[指代: xxx]` 只用于原文指代不明处，补出的对象有原文依据。
8. 长句拆分未改变句序逻辑，未合并或拆分段落。
9. 每段 NOTE 说明译法依据（术语依据 / 语序调整 / 占位符回填）。
10. status 与实际完成度一致（partial 列出未完成单元与原因，禁止 partial 写成 success）。

## 人工确认清单（写入 /app/output/verification.md 末尾）

- `[!UNCLEAR]` 全部位置与原因。
- pending 术语及建议译名。
- OCR 低置信行清单（如适用）。
- 图片公式/图片表格位置清单（如适用）。

## C. 最小运行清单（在提交包根目录逐条实测，均 exit 0）

```bash
python3 scripts/verify_alignment.py --bilingual examples/bilingual.md --glossary examples/glossary.csv --result examples/result.json --case examples/example-case.json --json
# 实测：verdict=pass，11/11，4 闸门 enforced，terminology rate=1.0（9/9）
python3 scripts/verify_alignment.py --bilingual examples/bilingual.md --glossary examples/glossary.csv --result examples/result.json --case examples/example-case.json --ablate all --json
# 实测：verdict=pass，9/11 applied，glossary_enforced=skipped_ablation
python3 scripts/gain_probe.py --json
# 实测：verdict=pass，full=pass degraded=pass，污染 19/19 vs 15/19，边界 11/11
python3 scripts/gain_probe.py --emit-into
# 实测：exit 0，examples/result.json 回写 gain_evidence.available=true
```
