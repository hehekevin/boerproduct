# LaTeX 编译错误诊断速查表

用法：编译 log 中以 `!` 开头的行是错误行。`scripts/latex_audit.py --log <file>` 会按本表自动归类并给出
`{error, line, category, root_cause, fix, repairable}`；手工修复时按「根因 → 最小修法」逐条处理。
级联报错时只修第一条根因，立即重编译；绝不做大段重写或顺手重构。

## 1. 命令与宏包类

| 错误信息 | 根因 | 定位方法 | 最小修法 |
|-|-|-|-|
| `Undefined control sequence` | 命令拼错，或宏包未加载，或命令用在导言区 | log 行号是 TeX 已读位置，通常偏后，向前回溯 5–15 行；`l.<n>` 断点前是完整命令 | 改拼写；导言区按序 `\usepackage`；确认命令属于正文还是导言 |
| `File 'xxx.sty' not found` / `.cls not found` | 宏包或文档类缺失 | log 中 `! LaTeX Error:` 之后的 File 行 | 换等效已装宏包；`\documentclass` 缺失时若平台提供就复制入工作目录，否则降级 `article` 并在 uncertainties 标注差异 |
| `Environment xxx undefined` | 环境名拼错或对应宏包未加载 | 同回溯法 | 改名或加载对应宏包（如 algorithm 需 `algorithm`+`algpseudocode`） |
| `Command \xxx already defined` | 宏包冲突或重复定义 | 看最近加载的宏包 | 移除冲突宏包或改用 `\renewcommand` |

## 2. 数学模式类

| 错误信息 | 根因 | 修法 |
|-|-|-|
| `Missing $ inserted` | 数学符号（`_ ^ \alpha` 等）出现在文本模式 | 用 `$...$` 包裹；正文下划线写 `\_`，上标符写 `\textasciicircum{}` |
| `Missing } inserted` / `ended by \end{xxx}` | 花括号/环境定界符不配对 | 从报错行向前找未闭合的 `{` 或 `$` 补齐；用审计器 C2 先查 |
| `Display math should end with $$` | `$` 与 `$$` 混用 | 统一用 `\[...\]` 或 equation 环境 |
| `Bad math environment delimiter` | equation/align 内再嵌套 `$$` | align 内每行 `\\` 分隔，不嵌套数学环境 |
| `Double subscript` / `Double superscript` | 同一符号两个下标或上标 | 用花括号分组：`x_{i}^{2}` |
| `\begin{align}` 处报 `Missing \begin{document}` | 公式出现在导言区 | 把公式移入 `document` 环境 |

## 3. 环境与配对类

| 错误信息 | 根因 | 修法 |
|-|-|-|
| `\begin{document} ended by \end{...}` / `ended by \end{xxx}` | 环境嵌套顺序错或漏 `\end` | 补齐 `\end` 或调整嵌套；用审计器 C1 先查 |
| `No counter 'xxx' defined` | 计数器环境名错 | 改用正确环境名 |
| `File ... not found`（`\includegraphics`） | 图片路径/文件名错 | 核对路径与扩展名；缺图用 `\fbox` 占位并标注 uncertainties |
| 列表报 `Something's wrong--perhaps a missing \item` | itemize/enumerate 缺 `\item` | 在列表项前补 `\item` |

## 4. 交叉引用与文献类

| 信息（含 Warning） | 根因 | 修法 |
|-|-|-|
| `LaTeX Warning: Reference 'x' undefined` | `\ref` 的 key 无对应 `\label`，或还需再编译一轮 | 先重编译一遍；仍报错则核对 key 拼写与 `\label` 是否存在（审计器 C3） |
| `LaTeX Warning: Citation 'x' undefined` | `\cite` 的 key 不在 `.bib`/`\bibitem` 中，或未跑 bibtex | 核对 key；补跑 latexmk 或手动 bibtex+编译 2 次（审计器 C4） |
| `There were undefined references` | 汇总提示 | 逐个按上两条处理 |
| `multiply defined` | 同一 `\label` 定义了两次 | 搜索 `\label{key}`，删除或重命名重复者（审计器 C3） |
| `Label(s) may have changed. Rerun` | 引用编号尚未收敛（正常） | 再编译 1–2 轮直到消失；latexmk 自动处理 |
| `No file xxx.bbl` | 未运行 bibtex/biber | 用 latexmk；或手动编译 → bibtex → 编译 2 次 |

## 5. 版面与字符类

| 错误信息 | 根因 | 修法 |
|-|-|-|
| `Overfull \hbox (badness ...)` | 内容溢出版心（长 URL、宽表） | 表格用 tabularx 调列宽；URL 用 `\url{}`；轻微溢出可接受但须记录 |
| `Underfull \hbox` | 排版过松（警告） | 通常可忽略 |
| `Not in outer par mode` | 浮动体内再嵌浮动体 | 把内层 figure/table 移出 |
| `Float too large` | 浮动体超过版心 | 用 `[p]` 或缩小图、缩列宽；禁止缩放掩盖溢出 |
| `Unicode character ... not set up` | pdflatex 收到非 ASCII 字符（中文、全角标点） | 改用 xelatex/lualatex + ctex（或 fontspec）；或删除全角字符（审计器 C7 在编译前就能拦） |
| `Missing \begin{document}` 且行号在导言区附近 | 导言区有正文内容，或 `\newtheorem`/`\usepackage` 写在 `\begin{document}` 之后 | 把该内容移到导言区或 `document` 环境内（审计器 C6） |
| `Misplaced alignment tab character &` | `&` 出现在表格/对齐环境之外 | 移入表格环境或改写为 `\&`（审计器 C8） |
| `Extra alignment tab has been changed to \cr` | 某行 `&` 数量超过列定义 | 减少 `&` 或增加列定义；合并单元格用 `\multicolumn`（审计器 C5） |
| `Can be used only in preamble` | `\usepackage` 写在正文 | 移到 `\begin{document}` 之前 |

## 6. 修后验证规则

1. 每修一处立即重编译，一次只改一个根因；改完重跑 `scripts/latex_audit.py --emit-into`。
2. 修复后错误必须减少或消失；若错误增多，回退该次修改。
3. 终态判定：无 `!` 错误行、无 undefined reference/citation、无 multiply defined labels、无需重编译。
4. 满 3 轮仍未通过时停止修复，按 SKILL.md 第 5 步如实记录 status、已试修法与剩余错误。
5. 编译器不可用（沙箱无 TeX）：只做静态审计（C1–C9/C11），status 用 `degraded_static_check`，不得伪造 `compiled`。
