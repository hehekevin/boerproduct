# SUBMISSION — 科研知识库问答（challenge-80dd5ddc · v3-grok68）

## 好任务

题目要求做一个可被 Agent 调用的 Skill，在组织方 3 个固定科研案例上完成「多文件检索、带来源引用的问答、证据回链、不确定性提示」，并以三件事判定成败：每个关键论断能落到具体文件/版本/段落；对知识库里没有依据的问题敢说"没有"并说明缺什么；换一个人能按提交记录把问答重走一遍。这正是科研资料管理里最常见、也最容易被"通顺但无法核对"的答案掩盖的问题。

## 好作品

本作品（`kb-grounded-qa`）把"语义判断"与"确定性簿记"分工：Agent 负责读与答，引擎保证可复核。

- **组织基础**：`filelib inventory` 产出带 sha256 的文件清单与重复副本组；`versions` 按内容优先规则输出别名、版本链（谁替代谁）与冲突（同名不同内容、管理性注记与内容证据矛盾）。
- **块索引**：`kb index` 为每块记录 source_id、文件 rel、locator（block.n）、sha256，索引可复建。
- **检索**：`kb search` 按 BM25 式打分返回候选块（分数、定位、原文片段）。
- **机械核验**：`kb validate` 要求每条引用文本逐字出现在所定位块中，否则 `citation_invalid`；无引用/无依据输出 `no_evidence`（并写 `missing`）或 `conflicting_evidence`，覆盖率（supported/claims）明示。
- **交付**：`emit` 写出 `result.json`（含 `case_id`、全部 `output_contract` 字段、`status`、`sources`、`uncertainty`、`changes`、`artifacts`）与 `qa_report.md`。
- **可靠体验**：脚本退出码语义清晰；不可读/无文本层文件进 skips 并在报告声明；`soffice_ops` 缺 LibreOffice 时诚实返回 unavailable。

本版（v3-grok68）相对基线（grok 第 4 期包 v2，平台 attempt 103883 / 105078 官方评分 68.0）只做两处小增量：
1. **命令兼容 + 补第 1 步命令**：`SKILL.md` 工作流改用 `PY="$(command -v python3 || command -v python)"` 调 `"$PY" "$SKILL/run.py"`（原写法 `python` 在只有 `python3` 的沙箱会失败）；并补上第 1 步 `filelib inventory`、`versions` 两条真实命令（原文只有文字没有命令）。`hk/`、`rlkit/` 功能代码零改动。
2. **补文档与链接**：新增 `README.md`（生态十项 + 最小自检清单）、`SUBMISSION.md`、`worklog.md`；`GITHUB_URL.txt` 与 SKILL.md 公开作品链接指向本次 week5 归档目录。

本地实测（2026-12-26，Python 3.13，合成 5 文件输入：1 重复副本 + 1 对版本文件）：
- `python3 selftest.py` → **12/12 PASS**（11 个模块 demo + 1 次端到端）；
- 全链路退出码 0：`probe`（5 文件）→ `extract`（5 文件）→ `filelib inventory`（`n_files 5 / n_skips 0 / n_duplicate_groups 1`）→ `versions`（`version_chains 1 / duplicate_groups 1 / conflicts 0`）→ `kb index`（8 blocks / 5 files）→ `kb search`（top score 4.6096）→ `kb validate`（3 条 claim：`supported 2 / unsupported 1`，无依据项 `no_evidence`，`coverage 0.667`）→ `emit`（`result.json` status=partial，12 个顶层键）；
- 篡改引文反例（quote 不在定位块中）→ `citation_invalid / weak_evidence`，`supported 0/1`，说明机械核验真实生效。

## 好效果

- **可核验**：任何引用都能回到"文件 + 版本 sha256 + locator + 逐字 quote"，`answer_audit.json` 记录每条论断的 supported / citation_invalid / no_citation 判定与覆盖率；评审可复跑同一组命令。
- **对缺证诚实**：库里没有依据的问题不会被编造回答，而是给出 `grade:no_evidence` 与缺什么；证据矛盾时两说并陈并给坐标。
- **复用性**：`run.py probe / extract / emit` 与 `rlkit` 12 个模块各有 `--demo`，可独立复用；全部中间产物为 JSON。
- **历史基线**：同一包在第 4 期由 grok（attempt 103883）与 boerdesk（attempt 105078）提交均获平台评分 68.0；本期（12 月赛期）本队最高 64.3333，最后 1 次额度以本包为基线做上述两处小增量，未改动引擎逻辑以控制回归风险。
- **诚实边界**：示例与 selftest 数据均为合成，不是正式案例结果；本文件不声称任何未实测的数字。
