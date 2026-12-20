# latex-write-compile（LaTeX 写作与编译 Skill，v3.0）

把科研内容写成可编译、可继续编辑的 LaTeX 文稿，或诊断并修复不能编译的 `.tex`；交付前用可执行的静态审计脚本（C1–C11）核对，并以结构化 `result.json` 交回。**在没有 TeX 发行版的沙箱里也能给出实质产出与可复核结论**；有 TeX 时接入编译-修复循环并解析 `.log`。

## 1. 包内容与版本（v3.0，2026-12）

| 路径 | 作用 | 大小 |
|---|---|---|
| `SKILL.md` | Skill 本体：9 条强制协议 + 五步流程 S1–S5 + C1–C11 表 + 异常处置（113 行） | 见文件 |
| `scripts/latex_audit.py` | 静态审计器（validator=`latex-write-compile/audit/3.0`）：C1–C11、闸门汇总、日志解析、`--emit-into`、`--ablate`、`--strict-exit`，退出码恒 0 | 纯标准库 |
| `scripts/gain_probe.py` | 增益自检：同夹具 full 臂 vs `--ablate all` 消融臂 + 19 类污染注入 + 13 项边界，`--emit-into` 写 `gain_evidence` | 纯标准库 |
| `examples/` | 最小可运行示意夹具：`main.tex`、`main.log.txt`、`result.json`、`example-case.json`、`README.md`（全部标「示意，非正式结果」） | 文本 |
| `resources/templates/academic-article.tex` | 默认学术文稿骨架（中文：`ctexart` + xelatex；英文可改 `article`）；已修正 v1 的中文+pdflatex 与 `\newtheorem` 位置缺陷 | 文本 |
| `resources/templates/writing-conventions.md` | 写法规范：编码与编译器选择、转义清单、公式/表/图/引用/结构 | 文本 |
| `resources/latex-error-cheatsheet.md` | 编译错误 → 根因 → 定位 → 最小修法（与审计器日志归类一致） | 文本 |
| `resources/compile-checklist.md` | 交付前自查清单（C1–C11 逐项 + 人工判读项） | 文本 |
| `resources/result-template.json` | result.json 输出模板（9 个契约字段 + `_note` 填写说明） | 文本 |
| `README.md` / `SUBMISSION.md` / `worklog.md` / `GITHUB_URL.txt` | 使用说明 / 提交说明 / 构建日志 / 归档链接 | 文本 |

脚本版本写在各文件头部 `VALIDATOR = "latex-write-compile/audit/3.0"`；无第三方依赖，不需要安装，直接把整个 `submission/` 目录作为 Skill 包使用（运行时安装到 `/skills/weekly-skill`，在包根目录执行 `python3 scripts/…`）。

## 2. 环境依赖与使用条件

- 运行环境：`python3`（≥3.8）+ 标准 POSIX shell。**不依赖** TeX 发行版、node、浏览器或网络。
- 有 TeX（latexmk / xelatex / lualatex / pdflatex）时：S4 编译-修复循环生效，`status` 可为 `compiled` / `partial` / `compile_failed`。
- 无 TeX 时（如仅 python3 的沙箱）：S4 跳过，`status=degraded_static_check`，`uncertainties` 注明「未经真实编译验证」，绝不伪造 `compiled` 或 `.log`。
- 适用：生成型（论文文本/Markdown/结构化笔记 → LaTeX）与修复型（修 `.tex` 编译错误），含中文或全英文，指定或不指定模板。不适用：图像设计排版、PDF 美化等与 LaTeX 无关的任务。

## 3. 调用方式（Harbor 契约）

- 输入：`/input/case.json`（`case_id`、材料、`output_contract`）+ `/input/task.md`；中间产物 `/app/work`；最终产物 `/app/output/`。
- 输出：`/app/output/main.tex`（可编辑源码）+ 支持文件 + `main.log`（有编译时）+ `result.json`（必须，含 `case_id` 与 `output_contract` 全部字段）。
- 预算：64 次模型请求 / 900 秒 / 单响应 16384 tokens。脚本（S3/S5 与 `gain_probe.py`）0 模型请求；正常路径约 4–10 次模型请求。
- 资源限制：≤50 个文本文件、单文件 ≤500KB、总量 ≤2MB、无符号链接、无预置答案。

## 4. 最小调用示例（示意，非正式案例结果）

```bash
# 在 submission/ 根目录执行
python3 scripts/latex_audit.py --tex examples/main.tex --log examples/main.log.txt \
  --result examples/result.json --case examples/example-case.json --json
python3 scripts/gain_probe.py --json
```

实测（本包内置夹具，可复现）：

- 审计器：`verdict=pass`，`checks 11/11`，5 个闸门全部 `enforced`，`labels 6 / refs 6 / tables 1 / floats 1 / log_errors 0 / compiler=pdflatex`。
- 增益探针：`verdict=pass`；污染注入 **19/19**（完整臂）对 **15/19**（`--ablate all` 消融臂，漏掉的恰是 C3/C4 四类）；边界 **13/13**，全部 `rc=0`（`--strict-exit` 例外：fail 时返回 1）。
- 同一审计器对 v1 旧模板 `academic-article.tex` 的结论：`verdict=fail`，命中 C6（`\newtheorem` 写在正文第 44 行）、C7（中文 218 字 + pdflatex + inputenc/fontenc[T1]）、C9（宽表缺 caption/label，第 75 行）；现行新模板静态 C1–C9 全过（无 `.log` 所以 C10 记 pending、verdict=partial，如实）。

完整输出样式见 `examples/README.md`；`examples/result.json` 里 `verification_auto`/`gain_evidence` 由脚本回写。

## 5. 在真实案例上怎么用

1. 读 `/input/case.json` 与 `task.md`，先把 `result.json` 骨架写进 `/app/output/`（协议 1），再按 SKILL.md S2 写 `main.tex`。
2. S3 跑审计器（不带 `--log`）修静态问题；有 TeX 时 S4 编译并带 `--log` 再跑，按 `compile_evidence.errors[]` 逐条修（最多 3 轮）。
3. S5 带 `--log`/`--result`/`--case` 加 `--emit-into` 定稿，并按实测结果填 `status`/`sources`/`changes`/`uncertainties`/`diagnostics`。

## 6. 适用范围、限制与失败处理

- 静态审计能拦「必错型」缺陷：环境/括号/`$` 不配对、悬空 `\ref`、重复 `\label`、缺 cite key 或 bib 条目、表格列数不符、模板必填项缺失、`\usepackage`/`\newtheorem` 写错位置、中文配 pdflatex、正文裸 `_ ^ & #` 与紧贴正文的 `%`、浮动体缺 caption/label、result 契约与 status 虚报。
- 不能替代真实编译：排版溢出、字体缺字、宏包冲突等需 `.log` 才能确认（C10）；无 TeX 时如实标 `degraded_static_check`。
- 启发式边界：C8 不扫宏定义行与 verbatim；C5 不解析自定义表格环境；C7 编译器判定顺序 `--compiler` > `% !TEX program` > 默认 pdflatex；C10 只读传入或同目录同名 `.log` / `.log.txt`。详见 SKILL.md §5 与 `gain_evidence.failure_conditions`。
- 失败处理：任何脚本异常都 `rc=0` 并把结论写进报告 JSON；`result.json` 必须始终存在且可解析，未完成项进 `uncertainties` 并如实降 `status`。

## 7. 复用与维护

- 复用到新赛题：只改 `examples/` 夹具与 `resources/` 规范，不改脚本核心；新增检查须在 `GATES`（`latex_audit.py`）与 `audit()` 同步登记，并更新 `resources/compile-checklist.md` 与 SKILL.md §2 表。
- 改 `resources/result-template.json` 的字段须同步 `DEFAULT_RESULT_FIELDS`（`latex_audit.py`）。
- 修订记录：v1（2026-12，9 文件 0 脚本，窗口内 attempt 141604 判题服务故障未计分）→ v2.0（2026-12-20，2 脚本 + 4 示例 + 5 资源，修正 v1 五处硬伤，见 `SUBMISSION.md`）→ v3.0（2026-12-20，仅修提交格式：示例日志改名 `examples/main.log.txt`，审计器日志自动发现兼容 `.log` 与 `.log.txt`；原因：平台格式预检拒绝 `.log` 扩展名。功能与自测数字不变）。
