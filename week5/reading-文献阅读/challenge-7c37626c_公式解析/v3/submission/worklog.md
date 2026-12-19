# worklog — formula-parse-r3（challenge-7c37626c v3）

## 1. 历史结果与诊断

- 我历史提交：150423=65.6667、141375=64.6667、103826=65.6667、92133=62.3333；150306=pending_review；场最高 83。
- v2 诊断（对照 fresh 题面新增「本版明确的共同输入与可评范围」）：
  - 无「来源 ID / source-formulas ⊆ publisher-source」守恒校验；`source_locator` 未强制含来源 ID；
  - 无结构保真校验（源 mfrac/msub/msup/msqrt/希腊字母 是否进 latex）；
  - 无确定性总校验（C1–C14）与增益探针（正常/退化/污染/边界），无 `SUBMISSION.md`；
  - 宣称「所有脚本退出码恒 0」但 mathml2latex/formula_check/schema_guard 实际返回 1/2/3；
  - `formula_check` 的 gap 登记检查过粗（blob 含 "gap" 即放行）；`result_scaffold` 不补 `sources`；
  - 缺失分支无专门守门（可填 computed、可反推公式、可冒充 answered）。

## 2. v3 方案（逐题单独处理 · 对齐新段落两支输入）

- 分支发现：`mathml2latex.py --discover` 判 catalog / missing（source-formulas 优先，其次 publisher-source）。
- 转换加固：保留来源 ID（id/xml:id/data-id/name）、输出 `source_locator`、`mathml_tags`、`greek` 供结构保真对照；
  Unicode 希腊字母与 `%` 正确转 `\pi` 等 / `\%`；空结果标 `failed` + `ambiguity_notes`。
- 符号对账加固：剔除 `\mathrm{}`/`\text{}` 文本与多字母上下标；单字母上下标计入；保留白名单复算。
- 重写 `verify_check.py`：C1–C14（契约、status 诚实、目录覆盖、latex 规范、结构保真+来源守恒、变量 provenance、
  符号覆盖、推导步骤、数值核验、缺失分支诚实、不确定登记、coverage 计数、self_check 防伪、claims/体积）
  + 分支门控 + `--ablate` + `--emit-into`；所有脚本退出码恒 0。
- 新增 `gain_probe.py`：正常 14/14 vs 退化（仅 C1）1/14，差 13 项；22 类污染（19 类 catalog + 3 类 missing）
  逐项只破坏一个语义面；边界：干净 catalog/缺失基线各 14/14、单检查消融 C8/C14 通过、确定性、self_check 篡改被 C13 抓。
- `result_scaffold.py` 补 `sources` 与 `--formulas` 回填；`schema_guard.py` 退出码 0；`check_result.py` 兼容入口。
- 文档：SKILL.md（分支 2A/2B、C1–C14 表、异常表）、references/formula-rules.md、resources/{result-template.json,checklist.md}、
  examples/（合成输入+示意输出+README，标注示例非正式答案）、README.md、SUBMISSION.md。

## 3. 本地实测

- 合成 catalog 探针（3 源节点 + publisher 4 节点）：discover=catalog；转换 3/3 full 保留来源 ID；
  symbol_audit PASS；verify_check PASS 14/14（连跑 3 次，含 --emit-into 后 C13 一致）；schema_guard PASS。
- gain_probe：verdict PASS；baseline 14、degraded 1、delta 13；22/22 污染被抓且 22/22 命中预期检查项；
  退化对照 0/22 被抓（检出能力差 13 项/22 类）；boundaries 全 true。
- 真实缺失分支探针：discover=missing；verify_check PASS 14/14（连跑 2 次）。
- 畸形边界：截断 XML→partial 非空文本规范；未知实体→full 非空；纯文本→partial；`--discover` 缺失→missing；
  无参数/不存在文件/校验失败 全部退出码 0。

## 4. 交付与限制

- 提交包仅文本（≤50 文件、单文件 ≤500KB、总量 ≤2MB）；无第三方依赖（纯标准库）；不预置正式答案。
- 限制：mtable 矩阵转换有限（partial）；多字母缩写整体登记；文本通道不保证结构层级；缺失分支不反推不填 0。
- GitHub 链接见 `GITHUB_URL.txt`（指向 week5/.../challenge-7c37626c_公式解析/v3/submission）。
