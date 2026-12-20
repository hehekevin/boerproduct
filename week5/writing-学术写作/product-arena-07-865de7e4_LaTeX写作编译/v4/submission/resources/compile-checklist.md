# 交付前自查清单（与 scripts/latex_audit.py 的 C1–C11 一一对应，外加编译闭环与数字回证）

先跑脚本，再看清单；不要只凭肉眼。运行期 Skill 在 `/skills/weekly-skill`，先按 SKILL.md §0.1 定位 `$SKILL_DIR`。

```bash
# 1) 编译闭环（有 TeX 或平台包装编译工具时；无 TeX 返回 status_guess=no_tex）
python3 "$SKILL_DIR/scripts/latex_build.py" --tex /app/output/main.tex --max-passes 4 --timeout 120 --out /app/work/build_report.json --json
# 2) 静态审计 + 日志解析 + 回写 verification_auto
python3 "$SKILL_DIR/scripts/latex_audit.py" --tex /app/output/main.tex --log /app/output/main.log \
  --result /app/output/result.json --case /input/case.json --emit-into
# 3) 数字回证（advisory）+ 回写 evidence_auto
python3 "$SKILL_DIR/scripts/evidence_map.py" --tex /app/output/main.tex --case /input/case.json \
  --result /app/output/result.json --emit-into
# 4) 增益自检 + 回写 gain_evidence（可跳过，但要在 result 里降级声明）
python3 "$SKILL_DIR/scripts/gain_probe.py" --emit-into --emit-target /app/output/result.json
```

| 编号 | 闸门 | 检查内容 | 不通过时怎么办 |
|-|-|-|-|
| C1 | syntax_integrity | `\begin/\\end` 按环境名逐层配对 | 按 `issues[].line` 补 `\end{...}` 或调嵌套 |
| C2 | syntax_integrity | 花括号 `{}`、数学 `$`、`\[ \]` 配对（跳过 `\{ \} \$` 等转义） | 从最后未闭合处补齐；`$` 奇数时定位最后一个 `$` |
| C3 | reference_closure | `\ref/\eqref/...` 引用的 `\label` 均存在、标签不重复（未引用标签仅提示） | 补 `\label` 或改 key；重复标签改名并同步 `\ref` |
| C4 | reference_closure | `\cite` 的 key 均在 `\bibitem` 或 `.bib` 条目中（未引用条目仅提示） | 补 `.bib`/`\bibitem` 或改 key |
| C5 | structure_fidelity | `tabular/tabularx/longtable/array` 每行 `&` 数（含 `\multicolumn`）等于列定义 | 增删 `&` / 改列定义 / 用 `\multicolumn` 合并 |
| C6 | structure_fidelity | `\documentclass`、`\title`、`\author`、`\begin{document}`、`\end{document}`；`\usepackage` 与 `\newtheorem` 只能在导言区；`\end{document}` 后不得有余文 | 补必填项；把定义/宏包移回导言区 |
| C7 | toolchain_compat | 正文含 CJK 时必须 xelatex/lualatex + ctex/xeCJK，不得 pdflatex+inputenc/fontenc[T1] | 按 `issues[].detail` 的修法改模板与编译命令 |
| C8 | structure_fidelity | 正文裸露的 `_ ^ & #`、紧贴正文的 `%`（疑为未转义百分号） | 转义为 `\_ \^ \& \# \%`，或进入数学/表格环境 |
| C9 | structure_fidelity | `figure/table`（含 `*`）均有 `\caption` 与 `\label` | 补 caption/label 并在正文 `\ref` |
| C10 | toolchain_compat | 有 `.log` 时：无 `!` 错误、无未定义引用/文献、无需重编译；每条 error 给出 line/category/root_cause/fix | 按 `compile_evidence.errors[]` 逐条修并重编译；无 `.log` 则 C10 记 pending（verdict 最高 partial） |
| C11 | traceable_result | `result.json` 含 `case_id` 与 `output_contract` 全部字段；`status` 合法且与证据一致（自述 `compiled` 必须有干净 `.log` 且静态审计无失败项）；`outputs.main_tex` 非空；`sources` 至少一条 | 补字段；按证据把 `status` 降为 `partial`/`degraded_static_check` 并在 `uncertainties` 写明原因 |

## 编译闭环与数字回证（脚本自动生成，交付前核对）

- [ ] `build_auto.status_guess`：`compiled` 才可进 `status=compiled`；`compile_failed` 按 `build_auto.errors[0]` 的 `line`/`fix` 做最小修改并重编译（最多 3 轮）；`no_tex`/`tex_missing` 如实写 `degraded_static_check` 与 `uncertainties`，不声称 `compiled`。
- [ ] `build_auto.commands` 记录实际引擎与命令（无编译为空数组）；`passes` 与实际轮次一致；`build_info.{compiler,passes,tex_distribution,notes}` 与之一致，不虚构版本号。
- [ ] `evidence_auto.unmatched[]` 逐条核对：确属材料外事实的写进 `uncertainties` 或补 `sources` 出处；`available=false` 时检查 `--tex`/`--case` 路径与材料目录（必要时 `--materials-dir`）。
- [ ] 材料在 PDF/Word 里时数字回证可能匹配不到：先用文本提取工具落成 `.txt`/`.md` 再跑，或把未匹配数字逐条人工列入 `sources`。

## 人工判读项（脚本不管、交付前逐条目检）

- [ ] 数字、术语、图表数据与原始材料逐条一致，无新增材料外事实（写进 `sources`）。
- [ ] 公式符号在正文首次出现处有定义；`\eqref` 编号连续。
- [ ] 表格数值与来源列对应，无串行错位；`caption` 与内容相符。
- [ ] 模板指定的必填项（标题、作者、摘要、关键词、JEL/分类号等）已填齐，缺项进 `uncertainties`。
- [ ] 交付物为可编辑 `.tex` 源码（+`.bib`），不是 PDF/截图/不可编译片段。
- [ ] `build_info` 记录实际编译器、命令、轮次、发行版（无编译则如实写 unknown，不虚构）。
- [ ] `build_auto`/`verification_auto`/`evidence_auto`/`gain_evidence` 由脚本 `--emit-into` 回写，未手写、互不覆盖。
