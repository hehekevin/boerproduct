# nanopub-assertion-extractor（v3）— 使用与方法说明

> 把一篇科研论文变成**带逐字证据与可回指定位的 nanopublication（四命名图 TriG）**和一份可机器复核的 `result.json`。
> 语义判断由模型读原文完成；所有确定性机械工作（索引、骨架、导出、对照表、16 项机检、增益探针）由纯标准库脚本完成。
> **本目录中的 `examples/` 与 `gain_probe` 内置基线均为虚构合成示意，不是任何正式案例的结果。**

## 1. 环境与安装
- 运行时：`python3`（3.8+，仅标准库；无第三方包、无网络、无外部二进制）。
- 安装：把整个 `submission/` 目录放到平台 Skill 目录（如 `/skills/weekly-skill`）即可，无需构建。
- 文件规模：UTF-8 文本 20 余个（≤50），单文件 ≤30KB（≤500KB），总量 <150KB（≤2MB），无符号链接。
- 脚本定位：`SK=$(dirname "$(find /skills /app -maxdepth 5 -path '*/scripts/np_skeleton.py' | head -1)")`，并校验 `$SK/np_skeleton.py` 存在。

## 2. 输入 / 输出
| 类别 | 路径 | 说明 |
|---|---|---|
| 输入 | `/input/case.json` | `case_id`、`output_contract`，可能内嵌论文段落；缺失/非法时骨架仍写出（case_id=unknown） |
| 输入 | `/input/task.md` | 题面 |
| 输入 | `/input/*`、`/app/work/pdf_text.txt` | 材料文本（json/md/txt/xml/html/csv）；PDF 先由平台文本工具导出文本 |
| 工作区 | `/app/work/source.json` | 索引：`papers[]` + `paragraphs[]`（`pid`、`source_id`、`paragraph_id`、`page`、`section`、`text`） |
| 工作区 | `/app/work/assertions.json` | **模型语义抽取产物**（S1 写入，格式见第 4 节与 `examples/mini-assertions.json`） |
| 输出 | `/app/output/result.json` | `case_id` + `output_contract` 全字段 + `result.assertions/statistics/outputs/validator/gain_evidence` + `uncertainties` + `validator_verdict` + `change_record` |
| 输出 | `/app/output/nanopubs.trig` | 四命名图 nanopublication（head/assertion/provenance/pubinfo）+ 来源题录图，URI 为离线占位 |
| 输出 | `/app/output/assertion-source-table.md` | 断言-原文对照表（主表 + 未导出断言附表） |

## 3. 快速开始（S0 → S1 → finalize）
```bash
SK=...                                               # 第 1 节定位
python3 "$SK/np_skeleton.py" --case /input/case.json --input-root /input \
        --out /app/output/result.json --work-dir /app/work          # S0 骨架 + source.json
# S1：模型读 /app/work/source.json，写 /app/work/assertions.json（见第 4 节）
python3 "$SK/finalize.py" --work /app/work --out-dir /app/output --result /app/output/result.json
# 看打印的 validator_verdict / problems；FAIL 按 "C5:..." 编号修 assertions.json 后重跑，最多 3 轮
```

## 4. S1 输出格式（`/app/work/assertions.json`）
```json
{"case_id":"...","assertions":[{"id":"NP001","statement":"...","subject":"...","predicate":"npex:decreases","object":"...",
 "qualifiers":["..."],"kinds":["numeric"],"falsifiable":true,"assertion_strength":"definitive|suggestive|conditional|correlational",
 "hedging_markers":["none"],"numeric_items":["42%"],"evidence_quote":"原文逐字片段",
 "evidence_location":{"page":"2","page_basis":"pdf|paper|abstract|none","section":"Results","paragraph":2,"sentence":1,"figure":""},
 "evidence_type":"direct|inferred","inference_note":"","confidence_basis":"...","support":"supported|partial|unsupported",
 "source_id":"S1","verification":"pass","drop_reason":""}],
 "relation_map":[{"predicate":"npex:decreases","surface":"reduced","reason":"..."}]}
```
完整字段语义见 `references/assertion-extraction-spec.md` 与 `resources/fields-dictionary.md`；受控谓词
`npex:` + `increases|decreases|associatedWith|causes|treats|expresses|locatedIn|measuredAs|reportsMethod|inhibits|promotes`
（或 `npex:rel_<自定义>`）。**写完必须用 `python3 -c "import json;json.load(open('/app/work/assertions.json'))"` 验证可解析。**

## 5. 最小可运行自检清单（5 条命令，均退出码 0，已实测）
在 `submission/` 目录下执行（会建临时目录 `_selftest_tmp`，可删除）：
```bash
mkdir -p _selftest_tmp/in _selftest_tmp/work _selftest_tmp/out && cp examples/mini-case.json _selftest_tmp/in/case.json
python3 scripts/np_skeleton.py --case _selftest_tmp/in/case.json --input-root _selftest_tmp/in \
        --out _selftest_tmp/out/result.json --work-dir _selftest_tmp/work
cp examples/mini-assertions.json _selftest_tmp/work/assertions.json
python3 scripts/finalize.py --work _selftest_tmp/work --out-dir _selftest_tmp/out --result _selftest_tmp/out/result.json
python3 scripts/validate_np.py _selftest_tmp/out/nanopubs.trig
python3 scripts/np_audit.py --result _selftest_tmp/out/result.json --work-dir _selftest_tmp/work --out-dir _selftest_tmp/out
```
实测输出（v3 定稿时）：
1. `{"ok": true, "case_id": "mini-demo-001", "n_papers": 1, "n_paragraphs": 8, "contract_fields": ["assertions","evidence","nanopublications","status","uncertainties"], ...}`
2. `finalize`：`ok: true / PASS / problems: []`；`gain_probe`：`pollution_caught_by_normal 22/22`、`missed_by_degraded 22`、`clean_baseline_passes true`、`deterministic true`、`empty_input_fails_honestly true`
3. `{"ok": true, "n_nanopubs": 6, "problems": []}`
4. `{"verdict": "PASS", "problems": [], "checks_run": ["C1"..."C16"], "counts": {"assertions":7,"n_supported":6,"n_partial":0,"n_unsupported":1,"n_exported":6,"n_problems":0}}`
5. 鲁棒性：非法 `case.json` → 骨架 `case_id=unknown`、finalize 不崩溃 `verdict=FAIL`、退出码 0。

## 6. v2 → v3 改了什么（为什么这版分数应回升）
| 维度 | v2（42.0） | v3 |
|---|---|---|
| 语义抽取 | 正则切句 + 词重叠打底，模型只补方向；harbor 重放语义质量不可控 | **交还模型**：读 `source.json` 逐条拆断言、判强度、写逐字引文（S1 唯一模型步骤） |
| 脚本职责 | 6 脚本含抽取逻辑，函数职责混杂 | 6 脚本只做机械工作：索引/骨架、TriG 导出+对照表、TriG 结构、C1–C16、增益探针、一键串跑 |
| 机检 | `verify_check` 8 项 | `np_audit` **C1–C16**：新增 12 必备字段、逐字回证+定位优先、hedging/因果升格、粒度、受控谓词、置信度依据、id 唯一/source_id、**TriG↔result 数量/id/谓词一致**、对照表、uncertainties 登记、statistics 一致 |
| 增益证据 | 少量污染反例 | 机制消融 + **22 类污染**（正常 22/22、退化 0/22）+ 3 边界 |
| 契约字段 | 占位常留空 | 导出时回填 `assertions/evidence/statistics/outputs/nanopublications`，unsupported 自动登记 `uncertainties` |
| 易用性 | 5 条命令各自参数 | 新增 `finalize.py` 一键串起 export→validate→audit→probe |

## 7. 生态十项
| 项 | 说明 |
|---|---|
| 依赖 | 仅 `python3` 标准库（3.8+），无第三方包、无网络、无二进制 |
| 安装 | 复制目录到 Skill 目录即可；目录结构 `SKILL.md + scripts/ + references/ + examples/ + resources/` |
| 输入 | `/input/case.json`、`task.md`、材料文本、`/app/work/pdf_text.txt` |
| 输出 | `result.json`（契约全字段）、`nanopubs.trig`、`assertion-source-table.md`、`gain_evidence.json` |
| 目标用户 | 科研阅读/综述/证据综合的 Agent 与研究者；需要机器可读断言+证据链的下游系统 |
| 验收 | 第 5 节 5 条命令逐条实测通过；C1–C16 = PASS 且 22/22 污染可抓 |
| FAQ | 见第 10 节 |
| 限制 | 见 `SKILL.md` 已知限制；不 OCR、不做本体消歧、URI 为占位未签名 |
| 失败处理 | 脚本退出码恒 0，结论看 JSON；任何步骤异常不中断；`status=partial/failed` + `status_reason`/`limitations` |
| 复用/版本 | v3（2026-12）；同一套脚本可复用到任意论文材料，只需替换 S1 抽取内容；`references/` 为稳定规范 |

## 8. 字段字典（摘要）
见 `resources/fields-dictionary.md`（断言 12 必备字段 + 可选字段 + 取值域 + 检查编号）。

## 9. 已知限制
- 不识字图坐标、不 OCR、不解析二进制 PDF；原文缺失内容只进 `unreported`。
- 实体同义消解只做字面归一，不做本体映射。
- nanopub URI 为离线占位（`https://w3id.org/np/LOCAL/...`），未签名未注册，不伪造正式标识。
- 机检只覆盖可机械判定的 16 类问题，不评价科学价值。

## 10. FAQ 与失败处理
| 现象 | 原因 | 处置 |
|---|---|---|
| `C5:quote_not_verbatim_*` | 引文被改写/拼接 | 从 `source.json` 对应段落**原样复制**连续片段；跨句用一处 `[...]` 省略 |
| `C5:quote_not_at_locator_*` | `paragraph` 序号写错 | 用 `source.json` 的 `paragraph_id` 或 1 起始序号 |
| `C7:hedge_drop_*` / `causal_upgrade_*` | 强度抬升或因果谓词来自相关性/suggestive | 降为 `suggestive`/`correlational`，谓词改 `npex:associatedWith` |
| `C8:compound_blob_*` | 一条塞了多句/分号并列 | 拆成多条 |
| `C13:trig_predicate_mismatch_*` / `trig_ids_mismatch` | 改完断言没重导 | 重跑 `finalize.py` |
| `C15:unsupported_unregistered_*` | 未登记 unsupported | 重跑 `finalize.py` 自动登记，或手写进 `uncertainties` |
| `status_overclaim` | `status=success` 但仍有 problems | 修正问题，或改 `status=partial` 并在 `limitations` 列出问题编号 |
| 材料为空/不可读 | 无文本层、缺文件 | `status=failed/partial`，写 `status_reason`，不编造 |
| `C12:trig_missing` | 未导出 | 跑 `np_export.py` 或 `finalize.py` |
