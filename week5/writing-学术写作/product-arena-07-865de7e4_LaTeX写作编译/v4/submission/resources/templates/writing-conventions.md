# 学术写作规范速查（公式、图表、引用、转义、编码）

本文件是 SKILL.md 的写法依据；`scripts/latex_audit.py` 的 C1–C9 把它们变成机械检查。

## 1. 编码与编译器（先定这一项，再写内容）

| 正文语言 | 文档类/宏包 | 编译命令 | 禁止 |
|-|-|-|-|
| 中文（含全角标点） | `\documentclass[UTF8]{ctexart}` 或 `\usepackage[UTF8]{ctex}` | `latexmk -xelatex main.tex`（或 `xelatex` 两遍） | pdflatex + inputenc/fontenc[T1] + 中文（必报 Unicode character） |
| 全英文 | `\documentclass{article}` | `latexmk -pdf main.tex`（或用 xelatex 亦可） | xelatex 下保留 inputenc/fontenc[T1] |
| 模板指定编译器 | 以模板注释 `% !TEX program = …` 为准 | 按模板 | 擅自更换模板要求的编译器 |

在源文件第一行写 `% !TEX program = xelatex`（或 `pdflatex`），`latex_audit.py` 的 C7 会读取它并与正文 CJK 情况比对。

## 2. 特殊字符转义清单

| 字符 | 正确写法 | 说明 |
|-|-|-|
| % | `\%` | 注释符；正文百分比必须转义，否则吞掉行尾 |
| & | `\&` | 表格列分隔符，正文中必须转义 |
| # | `\#` | 宏参数符，仅宏定义行可用 |
| _ | `\_` | 下标符；正文/文件名中必须转义（数学模式内除外） |
| $ | `\$` | 数学定界符 |
| ^ | `\textasciicircum{}` | 上标符（数学模式内除外） |
| ~ | `\textasciitilde{}` | 不换行空格符 |
| \ | `\textbackslash{}` | 反斜杠 |
| { } | `\{ \}` | 分组符 |
| 中文引号/全角标点 | xelatex+ctex 下可直接用 | pdflatex 下改用 `` `` '' `` 等 |

## 3. 数学公式规范

- 行内 `$...$` 或 `\(...\)`；独立公式 `\[...\]` 或 equation 环境；禁止 `$$...$$` 与 `$` 混用。
- 多行对齐推导用 `align`，每行 `\\` 结尾，需引用的行加 `\label`。
- 引用公式统一用 `\eqref{eq:xxx}`（需 amsmath，自动加括号）。
- 变量斜体默认；函数名用命令（`\sin \cos \exp \log`）；单位与文字下标用正体 `\mathrm{}`。
- 向量/矩阵用 `\mathbf{v}` 或 `\boldsymbol{\theta}`；集合用 `\mathbb{R}`。
- 定理环境（`\newtheorem{theorem}{定理}`）必须写在导言区；证明用 `proof` 环境。
- 符号首次出现时在正文中定义，公式与叙述一致。

## 4. 表格规范

- 学术表用 booktabs 三线表：`\toprule \midrule \bottomrule`，禁止竖线。
- 宽表防溢出：`tabularx` 的 `X` 列或 `p{宽度}`；禁止靠 `\scalebox` 缩放掩盖溢出。
- 合并单元格：横向 `\multicolumn{n}{列格式}{内容}`，纵向 `\multirow{n}{*}{内容}`。
- 跨页长表用 `longtable`。
- 每个 `table` 必须有 `\caption` 与 `\label{tab:xxx}`，caption 在表体之前；每行 `&` 数与列定义一致。
- 位置参数用 `[htbp]`，不用 `[H]` 强钉（除非必要）。

## 5. 图规范

- `\includegraphics[width=0.8\linewidth]{path}`，宽度用比例不用固定 cm。
- 每个 `figure` 必须有 `\caption` 与 `\label{fig:xxx}`，caption 在图体之后。
- 图片文件缺失时用 `\fbox{...}` 或 `\rule` 占位并保留 `figure` 环境，在 `uncertainties` 标注，不删除环境。

## 6. 引用与参考文献规范

- 正文引用一律 `\cite{key}`（或 natbib/biblatex 的 `\citep/\citet/\parencite`），禁止手写 `[1]`。
- 交叉引用一律 `\ref/\eqref`，禁止手写编号。
- `\label` 紧跟被引用对象：`\section{...}\label{sec:xxx}`，`\caption{...}\label{fig:xxx}`。
- `.bib` 方式：`\bibliographystyle{...}` + `\bibliography{refs}`；无 `.bib` 时用 `thebibliography` + `\bibitem{key}`。
- 交付前由脚本核对：`\ref/\cite` 的 key 集合与 `\label/\bibitem/.bib` 集合双向闭环（C3/C4）。

## 7. 结构规范（可维护性）

- 导言区顺序：文档类 → 编码/字体（英文）或 ctex（中文）→ 数学 → 图表 → 工具 → hyperref 最后；每行加注释。
- 章节层级不超过 `\subsubsection`；再深用段落标题。
- 自定义命令集中在导言区 `\newcommand`；不在正文中散落定义。
- 主文件与子文件用 `\input/\include` 划分时，编译入口始终是主文件；交付时列全支持文件。
