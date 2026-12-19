# 解析执行细则（parsing-rules v3）

供 SKILL.md 第 2–4 步引用的确定性规则。逐条执行，规则解决不了的留给 `unknown` + uncertainty，不猜。

## 1. 页眉页脚剥离

- **纯页码/版权正则行**：`Page N`、`N`、`N/M`、`doi:`、`https://`、`Downloaded from`、`© YYYY`、`Copyright`、`confidential`、`arXiv:` 等独立成行的文本行 → `header_footer`。
- **跨页重复带**：同一文本在 ≥2 个页面上出现在页首（y > 730）或页尾（y < 70）带 → 判为 running header/footer（期刊名、会议名、卷期页码行、running section 标题），重复的每一处都剔除。
- 剔除行计入 `header_footer_removed`；正文 paragraphs 不得残留纯页码行（verify_check C8 独立复算：纯页码行 + 跨页重复带出现次数 ≤ 已剔除数）。
- 首页的论文标题/作者行不属于页眉，保留。

## 2. 双栏阅读顺序

- 判定（与 verify_check C6 复算口径一致）：页内文本行 ≥6、x 跨度 ≥100、以 `(min_x+max_x)/2` 为中缝，左右各 ≥3 行 → 该页为双栏。
- 双栏页输出顺序：先左栏整栏（按 y 从上到下），再右栏整栏。
- 通栏元素（大标题、宽题注、摘要）按 y 坐标插入到正确位置。
- 三栏同理，按簇从左到右逐栏输出（当前实现对两栏稳健，三栏为最佳努力）。

## 3. 跨页段落合并

合并条件（同时满足才合并）：

1. 页 N 最后一个文本块以句号以外的标点或无标点结束（句子被截断）；
2. 页 N+1 首个文本块以小写字母、连字符词或接续词开头；
3. 两块都不属于标题、列表项、题注、参考文献条目。

合并动作：连字符断词去连字符拼接，其余逐字拼接；在 result.json `changes` 记 `{step: "merge", merged_pages: [N, N+1], order: <段落序号>}`。

## 4. 图表题注-正文引用配对

- 题注识别：以 `Figure N` / `Fig. N` / `Table N` / `图 N` / `表 N` 开头的独立文本块。
- 引用识别：正文中出现的同编号引用（如 `as shown in Figure 3`），记首次出现页码与片段。
- 配对：按编号一致配对，输出 `figure_id`、`caption`（逐字）、`page`、`cited_at`。
- 找不到单侧：保留已有侧，`pairing: "unmatched"`，登记 uncertainty（原因：caption not found / citation not found）。
- 题注文本必须逐字可回证（verify_check C5 复核）；表格题注还要进 `structure.table_captions` 与 `tables.json.table_id`。

## 5. 章节层级

- 优先用编号判定：`1.` / `1.1` / `2.3.1` / `I.` / `IV.A` 等前缀映射层级深度（数字点号个数即深度）。
- 无编号文档用字号/加粗线索推断，节点标 `level_source: "inferred"`；有编号标 `"numbered"`。
- 中文编章标题（`第一节`、`第3章`、`一、` 等）同样识别。

## 6. 参考文献

- 起点定位：`References` / `Bibliography` 标题所在页。
- 切分：以 `[N]` / `N.` 行首编号为界逐条切分；无编号时以缩进/悬挂缩进变化为界，标 `split_confidence: "low"`。
- 跨页条目按规则 3 合并。逐字保留，不改正文格式。

## 7. 公式与特殊字符

- 按提取原文保留字符序列（含 Greek 字母、上下标符号、运算符），标注 `page`。
- 判定为公式线：正文行内含 `= < > ≤ ≥ × ÷ ± √ ∑ ∫ ∏` 或希腊字母（与 verify_check C7 同口径）。
- 有编号的（`(1)`, `(2)`）随原文保留，不拆出。
- 提取乱码或丢失时值填 `"unknown"`，uncertainty 登记，不重写公式。

## 8. 证据定位约定

- 每个区块输出必带 `page`（物理页序，从 1 开始，按 `/Type/Page` 对象顺序）。
- 正文段落/标题/题注/公式/参考文献的文本必须能在该页源文本线里逐字找到（归一化空白后比较），否则计入 `unbacked_numbers`（verify_check C10）。
- 外部 MD 副本中每区块标题格式：`## [p.N] 区块类型 #序号`，保证人工可抽查回原文。

## 9. 表格网格（v3：`re` 矩形 + `m/l/h` 路径线段两路）

1. 逐页取 `/Contents`（单引用或数组），剥掉文本串与十六进制串后 tokenize 数字与算子。
2. 路径算子还原为线段：`x y w h re` 拆成四条边；`x1 y1 m x2 y2 l` 成一条线段；`h` 闭合回子路径起点；绘制算子（S/s/f/F/B/b/n）结束当前子路径。
3. 分类：|y1-y2| ≤ 0.6 → 横线；|x1-x2| ≤ 0.6 → 竖线；长度 <2 的忽略。
4. 共线聚类（tol 2.5）+ 区间相接/重叠合并（gap ≤4）→ 每条长线 `(coord, lo, hi)`。
5. 网格识别：竖线按 y 区间重叠 ≥50% 连通成组（至少 2 条竖线）；组内横线须落在竖线 y 范围内且覆盖组宽 ≥60%；去重后得到 `x_lines / y_lines`；`rows=|y|-1, cols=|x|-1`，`rows*cols≥2` 且非单框。
6. 单元格文本：页文本线按 `x_lines` 与 `y_lines` 二分定位（行自上而下、列自左而右，y ∈ [y_min-1, y_max-1]）；同一格多行按 y 降序拼接。
7. 题注：表格上方最近的 `Table N` / `表 N` 行作为 `table_id` 与 `caption`。
8. 无竖线的三线表 → 不产出表格，`note` 说明；检出竖线网格（≥3 横 ≥3 竖）的页必须至少 1 表（verify_check C9 复核）；单元格文本必须逐字可回证（同上）。
9. `--result` 把网格并入 `result.result.tables[].grid`，`tables.md` 输出真实单元格 Markdown。
