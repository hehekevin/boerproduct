# latex-write-compile（LaTeX 写作与编译 Skill，v4.0）

把科研内容写成可编译、可继续编辑的 LaTeX 文稿，或诊断并修复不能编译的 `.tex`；交付前用可执行的静态审计脚本（C1–C11）核对，用编译闭环脚本驱动真实编译与日志归因，用数字回证脚本核对成稿数字与材料出处，并以结构化 `result.json` 交回。**在没有 TeX 发行版的沙箱里也能给出实质产出与可复核结论**；有 TeX（或平台包装编译工具）时接入编译-修复循环并解析 `.log`。

## 1. 包内容与版本（v4.0，2026-12）

| 路径 | 作用 | 大小 |
|---|---|---|
| `SKILL.md` | Skill 本体：9 条强制协议 + 五步流程 S1–S5 + 脚本定位 + C1–C11 表 + 异常处置（137 行） | 见文件 |
| `scripts/latex_audit.py` | 静态审计器（validator=`latex-write-compile/audit/3.0`）：C1–C11、闸门汇总、日志解析、`--emit-into`、`--ablate`、`--strict-exit`，退出码恒 0 | 纯标准库 |
| `scripts/latex_build.py` | 编译闭环（tool=`latex-write-compile/build/4.0`）：探测引擎 → 选引擎（`--compiler` > `% !TEX program` > 中文选 xelatex、否则 pdflatex）→ 轮次编译（按需 bibtex/biber）→ 复用审计器日志解析；`--engine-cmd` 接平台包装编译工具；`--emit-into` 写 `build_auto`；恒 rc=0 | 纯标准库 |
| `scripts/evidence_map.py` | 数字回证（tool=`latex-write-compile/evidence/4.0`，advisory）：从 `.tex` 抽事实数字（剔除排版命令参数、单位、上下标、宏定义行）↔ case.json 文本 + 同目录材料数字，给出 `match_rate` 与 `unmatched[]`；`--emit-into` 写 `evidence_auto`；恒 rc=0 | 纯标准库 |
| `scripts/gain_probe.py` | 增益自检：同夹具 full 臂 vs `--ablate all` 消融臂 + 19 类污染注入 + **18 项边界**（含假引擎桩验证编译闭环两轮收敛/报错归因、数字回证匹配/缺失降级），`--emit-into` 写 `gain_evidence` | 纯标准库 |
| `examples/` | 最小可运行示意夹具：`main.tex`、`main.log.txt`、`result.json`、`example-case.json`、`README.md`（全部标「示意，非正式结果」） | 文本 |
| `resources/templates/academic-article.tex` | 默认学术文稿骨架（中文：`ctexart` + xelatex；英文可改 `article`）；已修正 v1 的中文+pdflatex 与 `\newtheorem` 位置缺陷 | 文本 |
| `resources/templates/writing-conventions.md` | 写法规范：编码与编译器选择、转义清单、公式/表/图/引用/结构 | 文本 |
| `resources/latex-error-cheatsheet.md` | 编译错误 → 根因 → 定位 → 最小修法（与审计器日志归类一致） | 文本 |
| `resources/compile-checklist.md` | 交付前自查清单（脚本命令 + C1–C11 逐项 + 编译/回证/人工判读项） | 文本 |
| `resources/result-template.json` | result.json 输出模板（9 个契约字段 + 脚本回写键说明 + `_note`） | 文本 |
| `README.md` / `SUBMISSION.md` / `worklog.md` / `GITHUB_URL.txt` | 使用说明 / 提交说明 / 构建日志 / 归档链接 | 文本 |

脚本版本写在各文件头部（`VALIDATOR` / `TOOL` 常量）；无第三方依赖，不需要安装，直接把整个 `submission/` 目录作为 Skill 包使用。运行期 Skill 安装在 `/skills/weekly-skill`，**不要照抄相对路径**，先按 SKILL.md §0.1 定位 `$SKILL_DIR` 再执行 `python3 "$SKILL_DIR/scripts/…"`。

## 2. 环境依赖与使用条件

- 运行环境：`python3`（≥3.8）+ 标准 POSIX shell。**不依赖** TeX 发行版、node、浏览器或网络。
- 有 TeX（latexmk / xelatex / lualatex / pdflatex）或平台包装编译工具时：S4 用 `latex_build.py` 跑编译-修复循环，`status_guess` 可为 `compiled` / `compile_failed` / `timeout`。
- 无 TeX 时（如仅 python3 的沙箱）：`latex_build.py` 返回 `available=false, status_guess=no_tex`，`status=degraded_static_check`，`uncertainties` 注明「未经真实编译验证」，绝不伪造 `compiled` 或 `.log`。
- 适用：生成型（论文文本/Markdown/结构化笔记 → LaTeX）与修复型（修 `.tex` 编译错误），含中文或全英文，指定或不指定模板。不适用：图像设计排版、PDF 美化等与 LaTeX 无关的任务。

## 3. 调用方式（Harbor 契约）

- 输入：`/input/case.json`（`case_id`、材料、`output_contract`）+ `/input/task.md`；中间产物 `/app/work`；最终产物 `/app/output/`。
- 输出：`/app/output/main.tex`（可编辑源码，文件名以 `output_contract` 为准）+ 支持文件 + `main.log`（有编译时）+ `result.json`（必须，含 `case_id` 与 `output_contract` 全部字段）。
- 预算：64 次模型请求 / 900 秒 / 单响应 16384 tokens。所有脚本（`latex_build.py` / `latex_audit.py` / `evidence_map.py` / `gain_probe.py`）均为 0 模型请求；正常路径约 4–10 次模型请求。
- 资源限制：≤50 个文本文件、单文件 ≤500KB、总量 ≤2MB、无符号链接、无预置答案。**平台格式预检对 Skill 资源扩展名有白名单**：`.log` 会被拒（本包示例日志因此命名为 `main.log.txt`，审计器自动发现 `.log`/`.log.txt`），`.md/.json/.py/.txt/.tex` 实测通过。

## 4. 最小调用示例（示意，非正式案例结果）

```bash
# 在 submission/ 根目录（或 "$SKILL_DIR"）执行
python3 scripts/latex_build.py --tex examples/main.tex --json
python3 scripts/latex_audit.py --tex examples/main.tex --log examples/main.log.txt \
  --result examples/result.json --case examples/example-case.json --json
python3 scripts/evidence_map.py --tex examples/main.tex --case examples/example-case.json --json
python3 scripts/gain_probe.py --json
```

实测（本包内置夹具，可复现）：

- 编译闭环：本机无 TeX → `available=false`、`engines_probed` 四项全 `false`、`cjk_detected=false`、`magic_compiler=pdflatex`、`status_guess=no_tex`、`build_ok=false`、`rc=0`；`--tex` 不存在 → `status_guess=tex_missing`、`rc=0`。真实编译路径在 `gain_probe.py` 里用假引擎桩验证：首轮写「Rerun」提示 → 第 2 轮收敛 `compiled (passes=2)`；首轮写 `! Undefined control sequence. l.12` → `compile_failed` 并给出 `line=12` 与归类。
- 审计器：`verdict=pass`，`checks 11/11`，5 个闸门全部 `enforced`，`labels 6 / refs 6 / tables 1 / floats 1 / log_errors 0 / compiler=pdflatex`。
- 数字回证：夹具 `tex_numbers=6`、`unique_numbers=6`、`matched_unique=6`、`match_rate=1.0`、`unmatched_total=0`（材料文本含示意数值：5 m/s、0.85/0.72/0.91/0.79、12.5%）；缺 tex 时 `available=false`、`rc=0`。
- 增益探针：`verdict=pass`；污染注入 **19/19**（完整臂）对 **15/19**（`--ablate all` 消融臂，漏掉的恰是 C3/C4 四类）；边界 **18/18**，全部 `rc=0`（`--strict-exit` 例外：fail 时返回 1）。
- 同一审计器对 v1 旧模板 `academic-article.tex` 的结论：`verdict=fail`，命中 C6（`\newtheorem` 写在正文第 44 行）、C7（中文 218 字 + pdflatex + inputenc/fontenc[T1]）、C9（宽表缺 caption/label，第 75 行）；现行新模板静态 C1–C9 全过（无 `.log` 所以 C10 记 pending、verdict=partial，如实）。

完整输出样式见 `examples/README.md`；`examples/result.json` 里 `build_auto` / `verification_auto` / `evidence_auto` / `gain_evidence` 四个键由四个脚本各自 `--emit-into` 回写、互不覆盖。

## 5. 在真实案例上怎么用

1. 读 `/input/case.json` 与 `task.md`，先把 `result.json` 骨架写进 `/app/output/`（协议 1），再按 SKILL.md S2 写 `main.tex`（有模板/类文件时以模板为骨架）。
2. S3 跑审计器（不带 `--log`）修静态问题；有 TeX 时 S4 用 `latex_build.py` 编译并按 `errors[]` 逐条修（最多 3 轮）；无 TeX 时按 `no_tex` 分支降级。
3. S5 依次跑四个脚本 `--emit-into` 定稿：`latex_build.py` → `build_auto`、`latex_audit.py` → `verification_auto`、`evidence_map.py` → `evidence_auto`（未匹配数字逐条核对，材料外事实写 `uncertainties`）、`gain_probe.py` → `gain_evidence`；再按实测填 `status`/`sources`/`changes`/`uncertainties`/`diagnostics`。

## 6. 适用范围、限制与失败处理

- 静态审计能拦「必错型」缺陷：环境/括号/`$` 不配对、悬空 `\ref`、重复 `\label`、缺 cite key 或 bib 条目、表格列数不符、模板必填项缺失、`\usepackage`/`\newtheorem` 写错位置、中文配 pdflatex、正文裸 `_ ^ & #` 与紧贴正文的 `%`、浮动体缺 caption/label、result 契约与 status 虚报。
- 不能替代真实编译：排版溢出、字体缺字、宏包冲突等需 `.log` 才能确认（C10）；无 TeX 时如实标 `degraded_static_check`。
- 编译闭环边界：引擎探测顺序 latexmk → xelatex → lualatex → pdflatex（含中文且未显式指定时跳过 pdflatex）；`--engine-cmd` 追加 `<tex 文件名>` 调用自定义包装命令；最多 4 轮（`--max-passes`），单次超时 120 秒（`--timeout`）；真实编译路径作者本机无 TeX，以假引擎桩验证流程与归因，不声称真实编译结果。
- 数字回证边界：仅做字面回证（去千分位/尾零规范化），不判语义；剔除排版命令参数、单位、上下标 `_{}`/`^{}`、`\newcommand` 行与超长串；材料目录排除被检 `.tex` 自身与 `result.json`/`build_report.json`/`evidence_auto.json` 防自证；advisory 不进 verdict。
- 启发式边界：C8 不扫宏定义行与 verbatim；C5 不解析自定义表格环境；C7 编译器判定顺序 `--compiler` > `% !TEX program` > 默认 pdflatex；C10 只读传入或同目录同名 `.log` / `.log.txt`。详见 SKILL.md §5 与 `gain_evidence.failure_conditions`。
- 失败处理：任何脚本异常都 `rc=0` 并把结论写进报告 JSON；`result.json` 必须始终存在且可解析，未完成项进 `uncertainties` 并如实降 `status`。

## 7. 复用与维护

- 复用到新赛题：只改 `examples/` 夹具与 `resources/` 规范，不改脚本核心；新增检查须在 `GATES`（`latex_audit.py`）与 `audit()` 同步登记，并更新 `resources/compile-checklist.md` 与 SKILL.md §2 表。
- 改 `resources/result-template.json` 的字段须同步 `DEFAULT_RESULT_FIELDS`（`latex_audit.py`）。
- 回写键分工固定：`build_auto` / `verification_auto` / `evidence_auto` / `gain_evidence`，任何脚本不得写别的键。
- 新脚本头部设 `sys.dont_write_bytecode = True`，避免运行期产生 `__pycache__` 混入提交包。
- 修订记录：v1（2026-12，9 文件 0 脚本，窗口内 attempt 141604 判题服务故障未计分）→ v2.0（2026-12-20，2 脚本 + 4 示例 + 5 资源，修正 v1 五处硬伤，见 `SUBMISSION.md`）→ v3.0（2026-12-20，仅修提交格式：示例日志改名 `examples/main.log.txt`，审计器日志自动发现兼容 `.log` 与 `.log.txt`；原因：平台格式预检拒绝 `.log` 扩展名）→ **v4.0**（2026-12-20，新增 `latex_build.py` 编译闭环与 `evidence_map.py` 数字回证，SKILL 补运行期脚本定位 §0.1 与模板分支、S4 改一条命令、S5 四键回写，增益边界 13→18；`latex_audit.py` 功能与版本号未改）。
