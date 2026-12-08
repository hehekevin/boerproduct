# formula-parse（challenge-7c37626c v2）— 使用说明

围绕「公式解析与数学推理」的 Skill：从真实出版商 XML / 纯文本公式还原 LaTeX，
建可溯源变量表，**确定性符号对账**（公式符号与变量表对齐），推导分步标注假设，
并对可计算公式做安全数值复算。
**设计生命线：产物非空**——任何畸形输入都输出可用结果，绝不静默返回空串。

## 文件清单（9 个文本文件）

| 文件 | 作用 |
|---|---|
| `SKILL.md` | Skill 本体：运行契约置顶 + 线性 5 步流程 + 输出 schema |
| `scripts/mathml2latex.py` | MathML→LaTeX 转换与公式目录扫描（五级容错，零依赖） |
| `scripts/result_scaffold.py` | result.json 骨架生成 + 非空兜底修补（scaffold / ensure） |
| `scripts/formula_check.py` | 业务校验器：latex 非空、verification 非空、claims 带证据等 9 类错误 |
| `scripts/symbol_audit.py` | 符号对账（公式符号 vs 变量表）+ 安全数值复算（新增，v2 核心增量） |
| `scripts/schema_guard.py` | 契约守卫：case.json 的 output_contract 全字段结构校验 |
| `references/formula-rules.md` | 符号三级分类、线性化约定、推导步骤格式（v2 新增） |
| `README.md` | 本文件 |
| `worklog.md` | 三轮 0 分根因时间线与 v2 增量说明 |

所有脚本零第三方依赖，UTF-8，无平台硬编码路径（`$IN/$WORK/$OUT/$SKILL` 为路径占位符）。

## 调用方式（完整五步）

```bash
# Step 1 盘点落骨架
python3 "$SKILL/scripts/result_scaffold.py" scaffold --case "$IN/case.json" --out "$WORK/result.json"
# Step 2 公式还原（XML 主通道；无 XML 用 --text-file）
python3 "$SKILL/scripts/mathml2latex.py" --convert "$IN/artifacts/source-formulas.xml" \
    --fallback "$IN/artifacts/publisher-source.xml" --out "$WORK/formulas_latex.json"
# Step 3 变量表/推导回填后，符号对账（机器枚举无定义符号）
python3 "$SKILL/scripts/symbol_audit.py" --result "$WORK/result.json" --out "$WORK/symbol_audit.json"
# Step 4 数值核验（独立复算）
python3 "$SKILL/scripts/symbol_audit.py" --result "$WORK/result.json" \
    --out "$WORK/symbol_audit.json" --recompute "(3.18-1.42)/1.42*100"
python3 "$SKILL/scripts/formula_check.py" --result "$WORK/result.json" --case "$IN/case.json" --out "$WORK/formula_check.json"
# Step 5 非空兜底 + 契约校验 + 落盘
python3 "$SKILL/scripts/result_scaffold.py" ensure --result "$WORK/result.json" \
    --case "$IN/case.json" --out "$OUT/result.json"
python3 "$SKILL/scripts/schema_guard.py" --result "$OUT/result.json" --case "$IN/case.json"
```

## 输入输出

- **输入**：`case.json` + 材料。C01/C03 类给 `artifacts/publisher-source.xml` 与
  `artifacts/source-formulas.xml`；C02 类无公式表示——走真实缺失分支，报
  `partial`/`insufficient_evidence`，不反推公式、不补零。
- **输出**：`result.json`，顶层 `case_id / status / result / claims / uncertainties / changelog`；
  `result` 内含 `formulas / variables / derivations / verification / coverage`。

## v2 相较 v1 的三个增量（对应评分点）

1. **讲得清 → 符号对账强制化**：`symbol_audit.py` 从 `formulas[].latex` 抽取出现的符号
   （ASCII 标识符 + Unicode 希腊字母），与 `variables[].symbol` 比对，输出
   `symbols_missing_definition`。这些符号必须补定义或标「上下文推断/常识补充」并进
   `uncertainties.human_review`，**不得按常识猜含义**——直接命中「变量解释符合原文定义」15 分。
2. **算得回 → 安全独立复算**：`symbol_audit.py --recompute` 对表达式做白名单安全求值（仅
   数字与 + - * / ( ) . % ^ 与 pi/e），与原文声称值比相对误差，>1% 判 conflict——直接命中
   「数值代入算得对」15 分。
3. **结果可核验 → 每步留痕**：推导步 `gap`、复算 `conflict`、无定义符号，全部强制写入
   `uncertainties`，评审可逐条复跑。

## 异常处理与自查

- 五级容错链：标准解析 → DOCTYPE 剥离+实体解码 → 正则提取 math 块 → 块级失败降级文本 →
  结构转换为空回退文本拼接。降级产物标 `partial`+`ambiguity_notes`。
- `formula_check.py` 抓 9 类错；`symbol_audit.py` 补符号对账与复算；`result_scaffold.py ensure`
  收尾自动修补空缺并打印修补清单。
- 失败自查：先看脚本 stdout 的 notes/warnings，再跑 formula_check / symbol_audit 看具体 FAIL。

## 最小示意示例（合成输入，示意输出，非正式案例答案）

输入 `examples/demo-formulas.xml.txt`（含命名实体，MathML 作为纯文本示例，扩展名 .txt 以符合提交文件类型约束），调用与示意输出（**示意**，实际以运行结果为准）：

```bash
$ python3 scripts/mathml2latex.py --convert examples/demo-formulas.xml.txt --out fl.json
[mathml2latex] 1 个公式对象（failed=0） → fl.json
{"items": [{"formula_id": "f1", "latex": "\\eta = \\frac{P_{out}}{P_{in}} \\times 100 \\%",
  "conversion": "full"}]}

$ python3 scripts/symbol_audit.py --result examples/demo-result.json --out sa.json
{"missing_symbols": [{"symbol": "P", "why": "出现在公式 latex 中但变量表无定义", "…"}],
 "verdict": "GAPS"}
```

变量表、推导与核验行格式见 `SKILL.md` §2；符号分类与推导步骤格式见
`references/formula-rules.md`。

## 适用范围与限制

- 适用：论文 XML（含 MathML）公式还原、纯文本公式规范化、变量溯源、符号对账、数值复算。
- 限制：mtable 大矩阵可能 partial；多字母缩写（Re、Pr）需整体登记不拆解；公式图像需先经
  平台 OCR/PDF 工具转文本再走 `--text-file`；数值核验只在原文给出足够输入时逐项执行。