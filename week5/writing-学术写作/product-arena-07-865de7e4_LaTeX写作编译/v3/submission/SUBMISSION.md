# SUBMISSION — 写作13｜LaTeX 写作与编译（latex-write-compile v3.0）

## 好任务

科研人员把论文材料、Markdown/Word 草稿写成 LaTeX，或拿到一份编译不过的 `.tex` 要修，最常见的需求是：**编译得通**（错误定位到文件/行号/根因，不停在第一条）、**改得对**（公式符号编号、表格列数与数值、交叉引用与参考文献、模板必填项）、**交得可用**（可编辑源码而非 PDF/截图）、**复现得了**（编译器、命令、轮次、发行版可复现）。这道题考的是把这些做成可被 Agent 调用、可在无 TeX 的沙箱里也给出实质产出的 Skill：把「肉眼读 log」变成机械可复核的 C1–C11 审计与诚实的状态报告。

## 好作品

- **入口**：`SKILL.md`（113 行）9 条强制协议 + 五步流程——S1 输入识别并先落 `result.json` 骨架 → S2 材料规范化与写稿（中文=xelatex+ctex，英文=article+pdflatex；导言区/定理环境/书写规范）→ S3 首轮静态审计并逐条修 → S4 有 TeX 时的编译-修复循环（日志解析、只修第一条根因、≤3 轮；无 TeX 降级 `degraded_static_check`）→ S5 交付前审计与 `--emit-into` 回写。
- **审计器**：`scripts/latex_audit.py`（validator=`latex-write-compile/audit/3.0`，纯标准库）做 C1–C11：C1 环境配对 / C2 花括号与 `$`、`\[ \]` 配对 / C3 `\ref↔\label` 闭环与重复标签 / C4 `\cite↔\bibitem/.bib` 闭环 / C5 tabular 列数 vs `&`（`\multicolumn` 豁免）/ C6 模板必填项与导言区结构 / C7 CJK×编译器匹配 / C8 正文裸 `_ ^ & #` 与紧贴正文的 `%` / C9 浮动体 caption+label / C10 日志解析（每条 error 给行号、归类、根因、最小修法、是否可修）/ C11 result 契约与 status 诚实性；5 个闸门（syntax_integrity / reference_closure / structure_fidelity / toolchain_compat / traceable_result），五态输出；任何路径 `rc=0`，`--emit-into` 把 `verification_auto` 写回 result.json，不覆盖其它字段。
- **增益自检**：`scripts/gain_probe.py` 用同一审计器对完整臂与 `--ablate all` 消融臂各跑一遍，叠加 19 类污染注入与 13 项边界（缺 tex / 空 tex / 坏 JSON / 未知参数 / `--strict-exit` / `--mode` 子集 / 无 log 标 pending / `--emit-into` 回写等），`verdict=pass` 才算通过。
- **资源**：`examples/` 4 个示意夹具 + README（均标「示意，非正式结果」）；`resources/` 模板/写法规范/错误速查表/自查清单/result 模板；默认模板 `academic-article.tex` 已改为 `ctexart`+xelatex、`\newtheorem` 在导言区、全部 label 被引用、宽表补 caption/label。
- **相对 v1 修掉的五处硬伤**：①0 脚本 → 2 个可执行脚本（10 项静态检查 + 日志解析 + 增益自检）；②SKILL.md 断链（`resources/escape-cheatsheet.md` 不存在）→ 全部引用指向实有文件（113 行 ≤150）；③模板自身编译缺陷（中文+inputenc/T1+pdflatex、`\newtheorem` 在正文）→ 已修；④依赖不存在的 `latex-compiler` 工具且降级分支无实现 → 以沙箱可跑的 python3 静态审计为主路径，无 TeX 也能产出并如实标 `degraded_static_check`；⑤无 `examples/`、无 `SUBMISSION.md`、空目录 `templates/` → 已补齐并删除空目录。

## 好效果

- **平台历史（诚实对照）**：窗口内本队 `xingyao` 的 v1（attempt 141604，12-04）因判题服务故障 `JudgeUnavailable` 未计分；窗口内两次 52.0 分（149853/150054，12-07）提交的是另一个包（`latex-writing-forge`），评语 `Partial credit — push your agent for a more complete, genuinely-derived solution`。窗口外 `xingyao` v1 为 57.0（11-19，第 3 期，同为该评语）。v2 针对「文字协议没有运行证据」补上可执行审计与自测。v2 首次提交 attempt 172108（12-20）未通过平台格式预检（示例日志 `examples/main.log` 属不支持的文件类型，未进入评测、不扣次数）；v3.0 只把该文件改为 `examples/main.log.txt` 并让审计器自动发现 `.log`/`.log.txt`，功能与自测数字不变。
- **本地实测（示意夹具，可复现）**：洁净夹具 `verdict=pass`、`checks 11/11`、5 闸门 `enforced`（labels 6 / refs 6 / tables 1 / floats 1 / log_errors 0）；污染注入 **19/19（完整臂）对 15/19（`--ablate all` 消融臂）**，被消融臂漏掉的 4 类恰是引用与文献闭环缺陷（悬空 `\ref`、重复 `\label`、缺 cite key、缺 bibitem）；边界 **13/13**，全部异常路径 `rc=0`。同一审计器对 v1 旧模板给出 `fail`（C6/C7/C9 三项，含具体行号 44/75），对现行新模板静态 C1–C9 全过（无 `.log` 则 C10 pending、verdict=partial）。
- **诚实边界**：以上增益证据是**同输入机制消融**（同一审计器两臂对照），证明「关掉引用与文献闭环闸门后会少拦一类缺陷」，**不是**平台基础 Agent 与 Skill Agent 的白板对照（后者由评测方生成）。包内不预置正式答案；沙箱无 TeX，因此不声称 `compiled`、不伪造 log/pdf；真实编译证据只在运行环境存在 TeX 时由 S4 产出并经 C10 解析。
