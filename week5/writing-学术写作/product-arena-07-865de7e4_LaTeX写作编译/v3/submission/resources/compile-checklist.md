# 交付前自查清单（与 scripts/latex_audit.py 的 C1–C11 一一对应）

先跑脚本，再看清单；不要只凭肉眼。

```bash
python3 scripts/latex_audit.py --tex /app/output/main.tex --log /app/output/main.log \
  --result /app/output/result.json --case /input/case.json --emit-into
python3 scripts/gain_probe.py          # 增益自检（示例夹具上的机制消融，可跳过但要在 result 里降级声明）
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

## 人工判读项（脚本不管、交付前逐条目检）

- [ ] 数字、术语、图表数据与原始材料逐条一致，无新增材料外事实（写进 `sources`）。
- [ ] 公式符号在正文首次出现处有定义；`\eqref` 编号连续。
- [ ] 表格数值与来源列对应，无串行错位；`caption` 与内容相符。
- [ ] 模板指定的必填项（标题、作者、摘要、关键词、JEL/分类号等）已填齐，缺项进 `uncertainties`。
- [ ] 交付物为可编辑 `.tex` 源码（+`.bib`），不是 PDF/截图/不可编译片段。
- [ ] `build_info` 记录实际编译器、命令、轮次、发行版（无编译则如实写 unknown，不虚构）。
- [ ] `verification_auto` 与 `gain_evidence` 由脚本 `--emit-into` 回写，未手写。
