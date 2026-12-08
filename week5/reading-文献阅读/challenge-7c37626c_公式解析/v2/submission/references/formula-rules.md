# 公式解析规则（formula-rules.md）

## 1. 符号三级分类（讲得清）

| class | 判据 | 处置 |
|-|-|-|
| 原文定义 | 材料有定义句（段落/公式号可指） | 直接入变量表，provenance=原文定义，必填 first_defined_at |
| 上下文推断 | 无定义句，但上下文唯一合理 | 入表 + provenance=上下文推断，进 uncertainties.human_review |
| 常识补充 | 通用数学记号（e、π、Σ） | 入表 + provenance=常识补充，进 uncertainties.human_review |

**红线**：`symbol_audit.py` 枚举出的「公式出现但变量表无定义」符号，不得按常识猜含义
——先查原文定义，查不到才标推断/补充。符号歧义（同符号多义，如 T 可表温度/周期）每处
出现单列条目，进 human_confirm。

## 2. 数值复算（算得回）

- 只用 `symbol_audit.py --recompute`（safe_eval：白名单数字与 + - * / ( ) . % ^ 与 pi/e），
  绝不用任意表达式执行。
- 复算结果与原文声称值比对：相对误差 >1% 记 conflict（写两边数值、来源、可能原因：单位/
  符号/舍入）。
- 单位不一致只标记不换算（换算引入新数值）。

## 3. 推导步骤格式（推得顺）

```
S1: 输入=式(1)；操作=两边取对数；输出=ln y = a + b x；假设=y>0
S2: 输入=S1、式(3)；操作=代入 a=0.5；输出=…；近似=小扰动线性化
```

每步必须含：输入、操作、输出、假设/近似/边界条件；跨公式引用写成依赖（"依赖：式(3)"）；
原文跳步标 `gap:true` 并进 uncertainties。

## 4. 异常与降级

| 情形 | 处置 |
|-|-|
| 无 MathML/XML（C02 缺失分支） | 核对可核对项；缺失对象的推导/复算报 partial + insufficient_evidence；不反推公式不填 0 |
| XML 解析失败 | anomalies 记录；降级 PDF/文本层抽公式，标 source=pdf-text |
| 公式为图片 | 保留编号与上下文引用；本体不猜，gaps 记录 |
| 代入无解/复算不符 | conflicts 记录（声称值 vs 复算值 vs 来源）；不凑数 |

维护 v2（2026-12）· Kevin/xingyao