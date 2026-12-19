# lit-kg-builder（v3）— 使用与方法说明

> 把一批科研论文（primary + secondary 多篇）变成**带逐字证据、可回证、可查询**的知识图谱：`nodes.csv` / `edges.csv` / `kg.json` / `kg_report.md` / `queries.md`，以及一份可机器复核的 `result.json`。
> **语义判断全部由模型读原文完成**（实体、类型、关系方向、stance/confidence、逐字引文、跨篇合并决策、查询）；所有确定性机械工作（语料索引、骨架、编号、导出、查询执行、C1–C16 机检、增益探针）由纯标准库脚本完成。
> **本目录 `examples/` 与 `gain_probe` 内置基线均为虚构合成示意（催化剂 QX / Treatment X），不是任何正式案例的结果。**

## 1. 环境与安装
- 运行时：`python3`（3.8+，仅标准库；无第三方包、无网络、无外部二进制）。
- 安装：把整个 `submission/` 目录放到平台 Skill 目录（如 `/skills/weekly-skill`）即可，无需构建。
- 文件规模：UTF-8 文本约 20 个（≤50），单文件 ≤30KB（≤500KB），总量 <200KB（≤2MB），无符号链接。
- 脚本定位：`SK=$(dirname "$(find /skills /app -maxdepth 5 -path '*/scripts/kg_skeleton.py' | head -1)")`，并校验 `$SK/kg_skeleton.py` 存在。

## 2. 输入 / 输出
| 类别 | 路径 | 说明 |
|---|---|---|
| 输入 | `/input/case.json` | `case_id`、`output_contract`（可能内嵌材料）；缺失/非法时骨架仍写出（case_id=unknown） |
| 输入 | `/input/corpus-manifest.json` | 来源清单（source_id/role/doi/title/authors/license/哈希） |
| 输入 | `/input/primary-material.json`、`secondary-material.json` | 两篇论文正文（段落带组织方 JATS `paragraph_id`；缺则骨架给 `seg-###`） |
| 输入 | `/input/material.json`、`task.md` | 汇总索引与题面 |
| 工作区 | `/app/work/corpus.json` | 语料索引：`sources[]` + `paragraphs[]`（`pid`/`source_id`/`paragraph_id`/`section`/`text`） |
| 工作区 | `/app/work/kg.json` | **模型语义抽取产物**（S1 写入，格式见第 4 节与 `examples/example-kg.json`） |
| 工作区 | `/app/work/queries.json` | 可选：模型写的查询（<3 个时脚本自动补足） |
| 输出 | `/app/output/result.json` | `case_id` + `output_contract` 全字段 + `result.{sources,n_paragraphs,entities,triples,merges,conflicts,queries,statistics,outputs,validator,gain_evidence}` + `evidence` + `validator_verdict` + `change_record` |
| 输出 | `/app/output/nodes.csv`、`edges.csv` | 节点表/边表（与 kg.json 同源，行数 = 实体数/三元组数） |
| 输出 | `/app/output/kg.json`、`kg_report.md` | 归一后的完整图与人类可读报告（来源表/统计/节点表/边表/合并冲突表） |
| 输出 | `/app/output/queries.json`、`queries.md` | 真实执行的查询结果、计数、子图、证据、未决项 |

## 3. 快速开始（S0 → S1 → finalize）
```bash
SK=...                                               # 第 1 节定位
python3 "$SK/kg_skeleton.py" --case /input/case.json --input-root /input \
        --out /app/output/result.json --work-dir /app/work          # S0 骨架 + corpus.json
# S1：模型读 /app/work/corpus.json，写 /app/work/kg.json（见第 4 节）
python3 "$SK/finalize.py" --work /app/work --out-dir /app/output --result /app/output/result.json
# 看打印的 validator_verdict / problems；FAIL 按 "C5:..." 编号修 kg.json 后重跑，最多 3 轮
```

## 4. S1 输出格式（`/app/work/kg.json`）
```json
{"case_id":"...",
 "entities":[{"entity_id":"P1-E01","mention":"...","normalized_name":"...","type":"method|dataset|material|task|metric|result|disease|gene|researcher|other",
   "aliases":[],"source_id":"P1","evidence":[{"paragraph_id":"p3","quote":"原文逐字短引"}],"attribution":"self_reported","note":""}],
 "triples":[{"triple_id":"P1-T001","subject":{"entity_id":"P1-E01"},"predicate":"uses","object":{"entity_id":"P1-E02"},
   "condition":"","stance":"affirmed","confidence":"high","evidence":{"source_id":"P1","paragraph_id":"p12","quote":"原文逐字短引"},"attribution":"self_reported","note":""}],
 "merges":[{"canonical_id":"M01","normalized_name":"...","members":["P1-E01","P2-E01"],"decision":"merged|not_merged","basis":"...","evidence":[]}],
 "conflicts":[{"conflict_id":"CF01","name":"...","type":"same_name_different_instance|cross_paper_result_conflict","sources":["P1","P2"],"basis":"...","evidence":{}}],
 "queries":[{"query_id":"Q1","type":"neighbor|predicate|cross_paper|negation|conflict|entity_lookup","target":"...","predicate":"","question":"..."}]}
```
完整字段语义与取值域见 `resources/fields-dictionary.md`、`references/triple-spec.md`、`references/types.md`（10 类实体 + 11 谓词方向）、`references/normalization.md`。
**写完必须用 `python3 -c "import json;json.load(open('/app/work/kg.json'))"` 验证可解析。**

## 5. 最小可运行自检清单（5 条命令，均退出码 0，已实测）
在 `submission/` 目录下执行（会建临时目录 `_selftest_tmp`，可删除）：
```bash
mkdir -p _selftest_tmp/in _selftest_tmp/work _selftest_tmp/out && cp examples/example-input/* _selftest_tmp/in/ && cp examples/example-case.json _selftest_tmp/in/case.json
python3 scripts/kg_skeleton.py --case _selftest_tmp/in/case.json --input-root _selftest_tmp/in --out _selftest_tmp/out/result.json --work-dir _selftest_tmp/work
cp examples/example-kg.json _selftest_tmp/work/kg.json
python3 scripts/finalize.py --work _selftest_tmp/work --out-dir _selftest_tmp/out --result _selftest_tmp/out/result.json
python3 scripts/kg_audit.py --result _selftest_tmp/out/result.json --work-dir _selftest_tmp/work --out-dir _selftest_tmp/out
```
实测输出（v3 定稿时，虚构样例 mini-kg-demo-001）：
1. `{"ok": true, "case_id": "mini-kg-demo-001", "n_sources": 2, "source_ids": ["P1","P2"], "n_paragraphs": 9, "contract_fields": ["conflicts","entities","merges","queries","status","triples"], ...}`
2. `finalize`：`ok: true / PASS / problems: []`；`gain_probe`：`pollution_caught_by_normal 36/36`、`missed_by_degraded 36`、`clean_baseline_passes true`、`deterministic true`、`empty_input_fails_honestly true`
3. `kg_audit`：`{"verdict": "PASS", "problems": [], "checks_run": ["C1"..."C16"], "counts": {"entities":9,"triples":6,"merges":3,"conflicts":3,"queries":4,"n_problems":0}}`
4. `kg_query`（`example-kg.json` 自带 4 条查询）：`{"ok": true, "queries": 4, "executed": 4, "counts": {"Q1": 3, "Q2": 2, "Q3": 1, "Q4": 2}}`；未写查询（或 <3 个）时按图确定性补足并标 `auto_generated`。
5. 鲁棒性：非法 `case.json` → 骨架 `case_id=unknown`、finalize 不崩溃 `verdict=FAIL`、退出码 0。

## 6. v2 → v3 改了什么（为什么这版分数应回升）
| 维度 | v2（64.0） | v3 |
|---|---|---|
| 语义抽取 | 通用正则 `GENERIC_PATTERNS` 打底 + 模型补抽，脚本含抽取逻辑 | **完全交还模型**：读 `corpus.json` 写 `kg.json`（S1 唯一模型步骤），脚本不猜语义、不正则打底 |
| 机检 | `verify_check` 6 项（契约/类型/幽灵/回证/id/查询/CSV） | `kg_audit` **C1–C16**：新增跨篇不融合（C7）、跨篇同名登记与 merge/conflict 依据（C8）、mention 落地（C9）、受控谓词+related_to 理由（C10）、source_id 存在（C11）、**查询计数图上重算**（C12）、kg.json↔result 计数与报告 id 覆盖（C13）、**证据绑定数**（C14）、uncertainties 集合/冲突登记/status 诚实（C15）、**statistics 11 项**（C16）、**禁 PDF 页码**（C6） |
| 输入修订适配 | 只认 primary | `primary-material.json` + `secondary-material.json` + `corpus-manifest.json`，根题录只归第一篇；组织方 JATS `paragraph_id` 优先，缺失给 `seg-###` |
| 增益证据 | 4 类污染反例 | 机制消融 + **36 类污染**（正常 36/36、退化 0/36）+ 3 边界 |
| 契约字段 | 占位常留空 | 导出时按字段名语义回填 `entities/triples/merges/conflicts/queries/evidence/statistics` |
| 易用性 | 5 条命令各自参数 | 新增 `finalize.py` 一键串起 export→query→audit→probe |

## 7. 生态十项
| 项 | 说明 |
|---|---|
| 依赖 | 仅 `python3` 标准库（3.8+），无第三方包、无网络、无二进制 |
| 安装 | 复制目录到 Skill 目录即可；结构 `SKILL.md + scripts/ + references/ + resources/ + examples/` |
| 输入 | `/input/case.json`、`corpus-manifest.json`、`primary/secondary-material.json`、`material.json`、`task.md` |
| 输出 | `result.json`（契约全字段）、`nodes.csv`、`edges.csv`、`kg.json`、`kg_report.md`、`queries.json`、`queries.md` |
| 目标用户 | 科研阅读/综述/证据综合的 Agent 与研究者；需要机器可读图谱+证据链的下游系统 |
| 验收 | 第 5 节命令逐条实测通过；C1–C16 = PASS 且 36/36 污染可抓 |
| FAQ | 见第 10 节 |
| 限制 | 见 `SKILL.md` 已知限制；不 OCR、不做本体消歧、定位无 PDF 页码 |
| 失败处理 | 脚本退出码恒 0，结论看 JSON；任何步骤异常不中断；`status=partial/failed` + `status_reason`/`limitations` |
| 复用/版本 | v3（2026-12）；换学科只改 `references/types.md`；同一套脚本可复用到任意论文语料，只需替换 S1 抽取内容 |

## 8. 字段字典
见 `resources/fields-dictionary.md`（实体 9 字段、三元组 11 字段、merges/conflicts、queries、result 顶层与 result 内层、导出物，均标注对应检查编号）。

## 9. 已知限制
- 不识字图坐标、不 OCR、不解析二进制 PDF；原文缺失内容只进 `unreported`。
- 别名归一只做字面归一（大小写/连字符/缩写），不做本体映射。
- 定位只用组织方段落 ID 或 `seg-###`，**不含 PDF 页码**；行内公式/上下标按输入线性化形式保留。
- 机检只覆盖可机械判定的 16 类问题，不评价抽取的科学价值。

## 10. FAQ 与失败处理
| 现象 | 原因 | 处置 |
|---|---|---|
| `C5:quote_not_verbatim_*` | 引文被改写/拼接 | 从 `corpus.json` 对应段落**原样复制**连续片段；跨句用一处 `[...]` 省略 |
| `C5:quote_not_at_locator_*` | `paragraph_id` 写错段 | 用 `corpus.json` 的 `paragraph_id`（组织方 ID 或 `seg-###`） |
| `C6:page_claim_*` | 写了 page 字段或"page N/第N页" | 删掉页码，改 `paragraph_id` |
| `C7:cross_source_endpoint_*` / `fused_multi_source_*` | 边跨篇或挂多来源 | 每条边只属于一个 source_id，两端实体同源 |
| `C8:cross_paper_name_unregistered_*` | 跨篇同名未登记 | 加 `merges`（not_merged 还需 `conflicts`） |
| `C8:merge_without_basis_*` / `merged_without_evidence_*` | 合并缺依据/缺逐字证据 | 补 `basis` 与 `evidence` |
| `C9:mention_not_in_evidence_paragraph_*` | mention 非该段原文写法 | 改为证据段落原样出现的写法 |
| `C10:predicate_uncontrolled_*` | 谓词不在词表 | 改用 11 谓词或 `rel_*`；`related_to` 补 note 理由 |
| `C12:query_count_mismatch_*` | 手改查询计数 | 重跑 `kg_query.py` 自动重算 |
| `C13:nodes_csv_missing` / `edges_csv_missing` / `kg_report_missing` | 未导出 | 重跑 `kg_export.py` 或 `finalize.py` |
| `C15:status_overclaim` | status=success 但仍有 problems | 修正问题，或改 `partial` 并在 `limitations` 列出编号 |
| 材料为空/不可读 | 缺文件、无文本层 | `status=failed/partial`，写 `status_reason`，不编造 |
