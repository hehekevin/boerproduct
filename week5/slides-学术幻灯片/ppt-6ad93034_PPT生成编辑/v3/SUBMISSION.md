# SUBMISSION — deck-edit-skill v3（ppt-6ad93034 学术 PPT 生成与编辑，第5期 v3 包）

## 好任务

把论文或科研材料组织成结构清楚、证据可追溯、可编辑并符合模板的学术汇报 PPT：页级主张、证据映射、逐页 diff、导出渲染校验。

本题真实难点：

1. **生成与编辑两条路径都要可核验**：从零生成要按论文贡献排页序、每页一主张、要点 ≤5 条；对已有 deck 的改动要 source-preserving
   （只改点名页，其余页与母版保持不动），并留版本快照、逐页 diff 与渲染校验。
2. **证据链逐字可追溯**：带数字/单位的事实必须 `type=quote` 且逐字引论文原文，图注用原文，禁止假数据曲线与占位图。
3. **命令要能在沙箱里直接跑**：Harbor 运行环境只有 `python3`，没有 `python` 命令；v1 的 `SKILL.md` / `README.md` 里
   9 处 / 7 处示例命令写作 `python scripts/...`，照抄即 `command not found`，主链路第一步就断。

## 好作品

**Skill**：`deck-edit-skill`（v3）。窗口最高分包 v1：`SKILL.md` 五步主流程 + 8 个脚本（extract_pdf / pptx_build / pptx_edit / pptx_verify / evidence_check / layout_budget / render_preview / pptx_minimal）。

**本轮（v3，2026-12-26，只改文档、8 个脚本一字未动）**：

- `SKILL.md` 9 处、`README.md` 7 处命令统一由 `python ` 改为 `python3 `（`python-pptx` 等词不动）。
- 追加「解释器约定（v3 增量）」：所有命令一律 `python3`；若环境只有 `python`，用
  `PY="$(command -v python3 || command -v python)"` 再 `"$PY" scripts/...` 调用。
- `SKILL.md` 追加后 159 行，精简空行至 **150 行**（≤150 约束），内容未删。

**输入**：`/input/case.json`（`output_contract`）+ 论文/材料（PDF/md/docx/txt）或起点 pptx。**输出**：`/app/output/deck.pptx`、
`evidence_map.jsonl`、`deck.v*.json` 快照、`diff_*.json`、`versions.jsonl`、`layout_log.json`、`verify_report.json`、`evidence_check.json`、
`previews/` 与 `result.json`。
**适用条件**：学术汇报 PPT 生成与跨轮定点编辑；零第三方依赖（python-pptx 缺失时自动降级纯标准库 `pptx_minimal`）。

## 好效果

以下数字来自本包内本地实测（Python 3.12/3.13）：

| 检查 | 命令 | 实测结果 |
|---|---|---|
| 残留 `python ` 命令 | 正则扫描 `SKILL.md` / `README.md` | 0 处 / 0 处 |
| `SKILL.md` 行数 | `wc -l` | 150 |
| 脚本语法 | `py_compile` 8 个脚本 | 8/8 通过 |
| SKILL.md 引用脚本 | 正则抽取 `scripts/*.py` 与目录比对 | 6 个全部存在（另 `layout_budget.py`、`pptx_minimal.py` 为被 import 的库） |
| 示例 | `json.load(examples/example-deck.json)` | 合法 JSON |

**诚实边界**：v3 只改文档（命令解释器与行数），未改任何脚本判据；示例为合成示意，非正式答案；
本版增量不构成平台白板对照，仅修复"照抄文档命令即失败"的环境兼容缺陷。
