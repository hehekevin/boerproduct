# 公式解析规则（formula-rules.md · v3）

## 1. 两个输入分支（题面「本版明确的共同输入与可评范围」）

| 分支 | 判据（discover.json） | 处置 |
|-|-|-|
| catalog | `artifacts/source-formulas.xml` 有 math 节点（若为 0 或缺失则看 `publisher-source.xml`） | 逐节点机器转换；`formula_id` 集合 == 源目录 ID 集合；`source_locator` 保留 `文件#来源ID`；`source-formulas.xml` 的 ID 必须是 `publisher-source.xml` 的子集 |
| missing | 两者都不存在或 0 个 math 节点（原快照无公式表示/逐条预测/可复算原始数据） | `formulas:[]`；`derivations:[]` 或全 `gap:true`；`verification` 全 `not_recomputable` + `missing` 且 `computed:null`；`coverage.not_recomputable=true`/`verified=0`；`status` = `partial` 或 `insufficient_evidence`；只核对明确指标与条件（claims 带 evidence）；**不反推公式、不把未知填 0** |

**公式目录不是线性化答案或推导**：`source-formulas.xml` 只提供 MathML 结构与来源 ID，LaTeX 必须由
`mathml2latex.py` 转换得到；不要用它反推论文里没有写出的推导步骤。

## 2. 结构保真对照（C5）

| 源节点标签 | LaTeX 必须包含 |
|-|-|
| `mfrac` | `\frac` |
| `msub` | `_{` |
| `msup` | `^{` |
| `msubsup` | `_{` 与 `^{` |
| `msqrt` / `mroot` | `\sqrt` |
| 希腊字母 `mi`（`&eta;`/`&pi;` 或 Unicode η/π） | 对应 `\eta`/`\pi`… |

`conversion=full` 缺任一标记 → C5 FAIL；若确因源结构超出支持范围而降级，改 `partial` + `ambiguity_notes`。

## 3. 符号三级分类（讲得清，C6/C7/C11）

| provenance | 判据 | 处置 |
|-|-|-|
| 原文定义 | 材料有定义句/段落/公式号可指 | 入变量表，必填 `first_defined_at` |
| 上下文推断 | 无定义句但上下文唯一合理 | 入表 + 登记 `uncertainties.human_review` |
| 常识补充 | 通用数学常数/记号（π、e） | 入表 + 登记 `uncertainties.human_review` |

**红线**：`symbol_audit.py` 报的 `symbols_missing_definition` 不得按常识猜含义——先查原文，查不到
标推断/补充并登记；未登记直接 C7 FAIL。

## 4. 数值复算（算得回，C9）

- 只用 `symbol_audit.py --recompute`（白名单：数字、`+ - * / ( ) . , % ^`、`pi`、`e`）。
- 相对误差 = |expected − computed| / max(|expected|, 1e-12)；`≤1%` 且 `within_tolerance=true` 才能
  `verified`；`>1%` 必须 `conflict` + `within_tolerance=false` + 登记 `uncertainties.conflicts`。
- 缺输入/缺原始数据 → `not_recomputable`、`computed:null`、`missing:[…]`；**单位不一致只标记不换算**。

## 5. 推导步骤格式（推得顺，C8）

```
S1: expression=…；using=[假设/近似/边界条件]；depends_on=[f1]；why_valid=…；gap=false
S2: 原文跳步 → gap=true，并在 uncertainties.unreported 登记 {"type":"derivation_gap","step_no":2}
```

每步必须有：输入/假设（`using`）、跨公式或前序依赖（`depends_on`）、成立理由（`why_valid`）、
是否跳步（`gap`）。

## 6. 异常与降级

| 情形 | 处置 |
|-|-|
| DOCTYPE / 命名实体 / 裸 & 或 < | 五级容错：标准解析→去 DOCTYPE+实体解码→正则提块→文本规范化→占位标记 |
| 截断/未闭合 math 块 | 正则回退提块 + 文本降级，标 `partial` + `ambiguity_notes` |
| 无 XML 有纯文本公式 | `--text-file` 通道 B，标 `partial` |
| 公式目录 0 节点但 publisher 有 | `--fallback` 自动切换并记 notes |
| 材料无公式表示/原始数据 | missing 分支：诚实 `partial`/`insufficient_evidence` |
| 复算不符/无解 | `conflict` 或 `not_recomputable`，不凑数不填 0 |

维护 v3（2026-12）· Kevin / xingyao
