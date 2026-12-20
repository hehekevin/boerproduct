---
name: latex-write-compile
description: "Author or repair LaTeX academic documents and deliver compilable, editable .tex sources with a static-audit-first verify loop and a structured result.json. Use when the task asks to convert paper text, structured notes, Markdown or Word drafts into LaTeX, adapt a manuscript to a journal or thesis template, or diagnose and repair LaTeX compilation errors. Trigger keywords: LaTeX, .tex, compile, 编译, pdflatex, xelatex, latexmk, bibtex, documentclass, 交叉引用, 参考文献, 编译错误. Works with or without a local TeX distribution (python3 only), always runs scripts/latex_audit.py before delivery, and reports honest status (compiled/partial/compile_failed/degraded_static_check)."
---

## 强制执行协议（最高优先级，先读本节再执行流程）

1. **第 0 步先落骨架**：读完 `/input/case.json` 与题面，第一个写盘动作是写 `/app/output/result.json` 骨架：`case_id` 取自 case.json，键名按 `output_contract` 逐字段生成（未完成值填 `unknown`/`[]`，不省略键），`status` 先填 `degraded_static_check`（或 `partial`）。此后该文件任何时刻必须存在且 JSON 可解析。
2. **字段一个不缺**：最终 result.json 含 `output_contract` 全部键；确实无法产出时保留键并填 `unknown`/`[]`/说明，原因写入 `uncertainties`，不编造数据、不虚构编译结果。
3. **静态审计先行**：交付前必须跑 `scripts/latex_audit.py`（C1–C11，纯 python3、0 模型请求）；`verdict=fail` 先按 `checks[].issues[].line/detail` 修源码再重跑；不靠肉眼替代脚本。
4. **广度优先**：先让 `main.tex` + `result.json` 以最小合格版本落盘，再加深内容；禁止在单一章节上耗尽预算。
5. **预算保护**：模型请求已用超过 48 次或运行超过 700 秒，立即停止新增写作，用现有内容装配收尾，未完成项列入 `uncertainties` 并如实降 `status`。
6. **退出码恒 0**：所有脚本任何路径退出码恒 0（结论看 JSON 的 `verdict`/`problems`/`pending`），失败也写盘、也交付；`--strict-exit` 仅在人工需要非零码时显式加。
7. **诚实 status**：`compiled` 只在有干净 `.log`（无 error、无未定义引用、无需重编译）且静态审计无失败项时使用；无 TeX 只能写 `degraded_static_check` 并注明「未经真实编译验证」。绝不伪造 log/pdf。
8. **增益层降级**：`gain_probe.py` 预算内跑不完时在 result.json 写 `gain_evidence: {"available": false, "reason": "budget_exhausted"}`，不得手写或虚构增益数字。
9. **不预置答案、不虚构记录**：提交包内示例均为「示意，非正式结果」；不写分数、账号、凭证；不改题面。

## 0. 契约速览

- 输入：`/input/case.json`（`case_id`、材料、`output_contract`）+ `task.md`；工作目录 `/app/work`；输出目录 `/app/output/`。
- 输出：`main.tex`（可编辑源码，必须）+ 支持文件（`.bib`/子 `.tex`/图源）+ `main.log`（有编译时）+ `result.json`（必须）。
- `result.json` 至少含：`case_id, status, task_summary, outputs{main_tex,supporting_files,build_artifacts,preview}, build_info{compiler,latexmk_available,tex_distribution,passes,notes}, sources[], changes[], uncertainties[], diagnostics{repair_rounds_used,errors_found[],remaining_warnings[]}`（以 case.json 的 `output_contract` 为准，缺的键补 `unknown`/`[]`）。
- `status ∈ compiled / partial / compile_failed / degraded_static_check`。
- 资源：`resources/templates/academic-article.tex`（默认骨架，中文=xelatex+ctexart）、`resources/templates/writing-conventions.md`（写法与转义）、`resources/latex-error-cheatsheet.md`（错误→根因→修法）、`resources/compile-checklist.md`（C1–C11 对照）、`resources/result-template.json`（输出模板）。

## 0.1 脚本定位（运行期必读）

Skill 运行期安装在 `/skills/weekly-skill`，而工作目录是 `/app/work`；**不要直接照抄 `python3 scripts/…`**（相对路径会找不到）。每条命令先定位再调用：

```bash
SKILL_DIR=/skills/weekly-skill
[ -f "$SKILL_DIR/scripts/latex_audit.py" ] || SKILL_DIR="$(cd "$(dirname "$(ls -d /skills/*/SKILL.md /app/skills/*/SKILL.md 2>/dev/null | head -1)")" && pwd)"
ls "$SKILL_DIR/scripts"   # 应看到 latex_audit.py / gain_probe.py / latex_build.py / evidence_map.py
```

若仍找不到，用本 `SKILL.md` 所在目录替换 `SKILL_DIR`；脚本不可用时不编造结论，在 result.json 里如实写 `status=partial` 与 `uncertainties`。

## 1. 五步流程（S1–S2 读输入与写内容，S3–S5 脚本与交付）

**S1 输入识别并落骨架**（0–1 次请求）：读 `/input/case.json` 与 `task.md`，确认：任务是「生成型」（把材料写成 LaTeX）还是「修复型」（修不能编译的 .tex）；是否指定模板/文档类/编译器/输出字段；材料形态（LaTeX/Markdown/纯文本/Word 文本）。记录 `case_id` 与 `output_contract` 字段清单，立即写 result.json 骨架（协议 1）。**以实际文件内容为准，不按文件名假设。**

**S2 材料规范化与写稿**（约 4–8 次请求）：
- 修复型：`.tex`/`.bib` 原样复制到 `/app/output/`，只做最小修改（见 S4），保留原结构与模板。
- 生成型：**若 `/input` 提供模板或类文件（`.cls/.sty`/模板 `.tex`）或题面指定期刊/会议/学位模板，以该模板为骨架填内容**——保留其 `\documentclass`、宏包与必填项（title/author/abstract/keywords 按模板写法），不要用默认骨架覆盖；未指定模板时用 `resources/templates/academic-article.tex` 骨架；中文材料用 xelatex+ctex（`ctexart` 或 `\usepackage[UTF8]{ctex}`，删 inputenc/fontenc[T1]），全英文可用 `article`+pdflatex；源文件第一行写 `% !TEX program = xelatex`（或 `pdflatex`）。写法按 `resources/templates/writing-conventions.md`：Markdown 标题→`\section/\subsection`、粗体→`\textbf`、列表→itemize/enumerate、特殊字符按第 2 节转义、公式→`$…$`/equation/align、表→booktabs 三线表（宽表 tabularx）、图→figure+caption+label、引用→`\cite`/`\ref`/`\eqref`、`\newtheorem` 等定义全部写导言区。
- 材料有数字/表格/引用时，边写边记 `sources[]`（claim→source→action），只写材料里有的事实；材料缺口/冲突/改写处记 `uncertainties[]` 与 `changes[]`。
- 写完立即把 `main.tex`（+`.bib`）写到 `/app/output/`，`outputs.main_tex` 填实际路径；**产物文件名以 case.json / task.md 的 output_contract 为准**，契约没写时才用 `main.tex`。

**S3 首轮静态审计（脚本，0 请求）**：
```bash
python3 "$SKILL_DIR/scripts/latex_audit.py" --tex /app/output/main.tex --result /app/output/result.json \
  --case /input/case.json --json
```
按 `checks[].issues[].line/detail` 逐条修（C1 环境配对、C2 括号/$、C3 ref↔label、C4 cite↔bib、C5 表格列数、C6 必填项与导言区、C7 CJK×编译器、C8 特殊字符、C9 浮动体、C11 契约），回 S2 改对应处；最多 3 轮，直到 C1–C9 无 fail（`verdict` 为 `pass` 或 `partial`）。

**S4 编译-修复循环（有 TeX 时；无 TeX 跳到 S5）**：
1. 一条命令完成探测-引擎选择-轮次-日志解析（0 模型请求）：
   `python3 "$SKILL_DIR/scripts/latex_build.py" --tex /app/output/main.tex --max-passes 4 --timeout 120 --out /app/work/build_report.json --json`
   读 `engine / status_guess / passes / errors[]`：`compiled` → 进 S5；`compile_failed` → 按 `errors[0]` 的 line 与 fix 做最小修改再跑；`timeout` → 二分注释大段内容定位；`no_tex` → `status=degraded_static_check`，`uncertainties` 写「本地无 TeX 发行版，仅完成静态审计，未经真实编译验证」，`build_info.{compiler,latexmk_available,tex_distribution}` 写 `unknown`/`false` 后进 S5；`tex_missing` → 先查路径与文件名。
   平台若提供包装式编译工具（资源清单里的 `latex-compiler` 等），用 `--engine-cmd "<命令>"` 接入同一循环（脚本追加 `<tex 文件名>` 调用它）。
2. 手工兜底（脚本不可用时）：`command -v latexmk xelatex lualatex pdflatex`；有 latexmk 用 `latexmk -xelatex main.tex`（中文）或 `latexmk -pdf main.tex`（英文）；无 latexmk 则 `xelatex|pdflatex -interaction=nonstopmode` 连续两遍（有 `.bib` 时中间跑 bibtex/biber）；单次编译超时 120 秒即中断并记录。
3. 独立读日志确诊：`python3 "$SKILL_DIR/scripts/latex_audit.py" --tex /app/output/main.tex --log /app/output/main.log --result /app/output/result.json --json`，读 `compile_evidence.errors[]`（每条含 line/category/root_cause/fix）与 `undefined_refs/undefined_cites/rerun_needed`；对照 `resources/latex-error-cheatsheet.md`。
4. 最小修改：只改第一条根因（log 行号偏后，回溯 5–15 行），改完立刻重编译；一次只改一处；错误增多则回退。最多 3 轮（`diagnostics.repair_rounds_used` 如实记）。
5. 终止：无 error、无未定义引用/文献、无需重编译且有干净 `.log` → 可写 `compiled`；满 3 轮仍失败 → `status=compile_failed`，把 `errors[]` 誊入 `diagnostics.errors_found[]` 并保留 `main.log`、`main.tex`，不掩盖。

**S5 交付前审计与回写（脚本，0 请求）**：
```bash
python3 "$SKILL_DIR/scripts/latex_build.py" --tex /app/output/main.tex --result /app/output/result.json --emit-into
python3 "$SKILL_DIR/scripts/latex_audit.py" --tex /app/output/main.tex --log /app/output/main.log \
  --result /app/output/result.json --case /input/case.json --emit-into
python3 "$SKILL_DIR/scripts/evidence_map.py" --tex /app/output/main.tex --case /input/case.json \
  --result /app/output/result.json --emit-into
python3 "$SKILL_DIR/scripts/gain_probe.py" --emit-into --emit-target /app/output/result.json
```
1. 四个脚本各写各的键、互不覆盖：`latex_build.py` → `build_auto`（引擎/版本/命令/轮次/错误，无 TeX 时 `available=false, status_guess=no_tex`）；`latex_audit.py` → `verification_auto`（verdict/gates/checks/counts/stats/compile_evidence）；`evidence_map.py` → `evidence_auto`（成稿数字在材料中的回证率与未匹配清单，advisory：不进 verdict，但未匹配数字要逐条核对，材料外事实写 `uncertainties`）；`gain_probe.py` → `gain_evidence`（机制消融自检，固定夹具，不占模型请求）。
2. 按 `problems` 与 `pending` 修到 `verdict=pass`；无编译器时 C10/C11 会进 `pending`、verdict 最高 `partial`，属正常，勿造假。
3. 定稿 `result.json`：`status` 与证据一致（协议 7）；`sources` 至少 1 条；`changes[]`/`uncertainties[]` 如实；`diagnostics` 填实际修复轮次与错误（无编译时 `errors_found` 为空数组，问题进 `uncertainties`）。
4. 交付物检查：`/app/output/` 下有 `main.tex`（可编辑）、`result.json`，有编译则 `main.log`/`main.pdf`；`uncertainties` 写清材料缺口与人工确认项。

## 2. 机械审计 C1–C11（`scripts/latex_audit.py`，逐项 `{id,item,expected,applied,match,note,issues}`）

| 检查 | 内容 | 闸门 |
|---|---|---|
| C1 | `\begin/\end` 按环境名逐层配对 | syntax_integrity |
| C2 | 花括号 `{}`、数学 `$`、`\[ \]` 配对（跳过转义） | syntax_integrity |
| C3 | `\ref/\eqref/...` ↔ `\label` 闭环，标签不重复 | reference_closure |
| C4 | `\cite` ↔ `\bibitem/.bib` key 闭环 | reference_closure |
| C5 | tabular/tabularx/longtable/array 列数 vs `&`（`\multicolumn` 豁免） | structure_fidelity |
| C6 | documentclass/title/author/begin/end document；`\usepackage`/`\newtheorem` 仅在导言区；`\end{document}` 后无余文 | structure_fidelity |
| C7 | CJK × 编译器匹配（中文 ↔ xelatex/lualatex+ctex/xeCJK；禁 pdflatex+inputenc 配中文） | toolchain_compat |
| C8 | 正文裸 `_ ^ & #`、紧贴正文的 `%`（疑未转义） | structure_fidelity |
| C9 | figure/table 必有 `\caption` 与 `\label` | structure_fidelity |
| C10 | 解析 `.log`：`!` 错误逐条给 line/category/root_cause/fix；undefined refs/cites；rerun | toolchain_compat |
| C11 | result 契约字段、case_id 一致、status 合法且与证据一致、outputs.main_tex、sources | traceable_result |

- 闸门五态：`enforced` / `failed` / `partial`（有检查未执行，如无 `.log`）/ `skipped_ablation`（`--ablate all` 仅用于机制消融）/ `skipped_not_run`（`--mode` 子集）。
- 退出码恒 0；`--json` 打印、`--out report.json` 存盘、`--mode syntax|refs|structure|toolchain|result` 单项自查、`--ablate all` 关闭 C3/C4、`--strict-exit` 可选。
- `gain_probe.py`：同夹具 full 臂 vs `--ablate all` 臂 + 19 类污染注入 + 18 项边界（缺 tex/空 tex/坏 JSON/未知参数/`--strict-exit`/`--mode`/无 log 标 pending/`--emit-into`/`latex_build` 假引擎桩两轮收敛与报错归因/`evidence_map` 数字回证），`--emit-into` 写 `gain_evidence`；`verdict=pass` 才算通过。
- 其余两个脚本：`latex_build.py`（探测引擎 → 选引擎 → 编译轮次含 bibtex/biber → 解析日志，回写 `build_auto`）；`evidence_map.py`（成稿数字 ↔ 材料数字，回写 `evidence_auto`，advisory）。

## 3. 异常处置

| 情形 | 处置 | status |
|---|---|---|
| 无 TeX / latex-compiler 不可用 | 只做静态审计（C1–C9/C11），`uncertainties` 注明「未经真实编译验证」，`build_info` 写 unknown | degraded_static_check |
| 编译超时（>120s） | 中断该轮，用最小可编译片段定位（注释大段内容二分），记录超时 | partial/compile_failed |
| 缺宏包/缺字体 | 换等效已装宏包；缺 `.cls` 时平台提供则用，否则降级 `article` 并标注版式差异 | partial |
| 报错级联 | 只修第一条根因后重编译，级联错误常随根因消失 | — |
| 缺图片源文件 | `\fbox`/`\rule` 占位保留 figure 环境，标注 uncertainties | 可 compiled/partial |
| 模板 `\documentclass` 不存在 | 用可用的 `article`/`ctexart` 并在 uncertainties 记差异 | partial |
| 材料为 Word/PDF | 平台文本提取工具取纯文本后按 S2 转换；格式丢失记入 changes | 可 success |
| 材料不足/冲突 | 不编造，逐条列 uncertainties；缺项保留键填 unknown | partial |
| 预算将尽 | 停止新增写作，装配已有 `main.tex` 与 result 收尾，未完成项如实列出 | partial |

## 4. 最小调用示例（示意，非正式案例结果）

```bash
# 以下示例假设已按 §0.1 定位到 $SKILL_DIR（或 cd 到包根目录）；examples/ 为示意夹具（标「示意，非正式结果」）
python3 scripts/latex_audit.py --tex examples/main.tex --log examples/main.log.txt \
  --result examples/result.json --case examples/example-case.json --json
# -> verdict=pass, 11/11 checks, 5 闸门 enforced, stats: labels 6 / refs 6 / tables 1 / floats 1 / log_errors 0
python3 scripts/gain_probe.py --json
# -> verdict=pass；污染注入 19/19（full）vs 15/19（--ablate all，只漏 C3/C4 四类）；边界 18/18，全部 rc=0
python3 scripts/evidence_map.py --tex examples/main.tex --case examples/example-case.json --json
# -> tex_numbers 6, matched 6, match_rate 1.0, unmatched_total 0（示意材料）
python3 scripts/latex_build.py --tex examples/main.tex --json
# -> 无 TeX 的写作环境：available=false, status_guess=no_tex（诚实降级，不声称 compiled）
```
示例产物在 `examples/`（`main.tex`/`main.log.txt`/`result.json`/`example-case.json`），全部标「示意，非正式结果」。

## 5. 已知限制与维护

- 纯标准库（python3 ≥3.8）、零第三方依赖；沙箱命令一律 `python3`。
- C8 为行级启发式：宏定义行内不扫、verbatim/`\verb` 跳过；C5 不解析自定义表格环境；C7 编译器判定顺序 `--compiler` > `% !TEX program` > 默认 pdflatex；C10 仅解析传入或同目录同名 `.log`（或 `.log.txt`）。
- 静态审计不能替代真实编译：它能拦「必错型」缺陷（配对、闭环、列数、CJK×编译器、必填项、日志解析），但排版溢出、字体缺字等只有编译才知道。
- 机制消融只证明「关掉引用与文献闭环闸门后本审计器确实少拦一类缺陷」，不等同于平台基础 Agent 白板对照。
- `latex_build.py` 的真实编译路径只在装有 TeX 的环境里生效；作者本地无 TeX，编译循环用假引擎桩验证（两轮收敛/报错归因），不声称任何真实编译结果；`evidence_map.py` 只做数字字面回证，不判断语义是否被正确使用。
- 维护：新增检查须在 `GATES` 与 `audit()` 同步登记并更新本表；改 `resources/result-template.json` 字段须同步 `DEFAULT_RESULT_FIELDS`；版本号写在各脚本头部 `VALIDATOR`。
