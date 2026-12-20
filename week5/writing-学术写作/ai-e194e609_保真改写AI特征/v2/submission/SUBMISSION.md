# 好任务

**面向的任务**：科研写作中的「保真改写」——编辑已圈定需要处理的 AI 式科研段落，要求把指定句段改得真正更好（重组句内信息、压缩无效重复、把抽象表态落到具体命题、去掉元话语与机械结构），同时保住原有事实、条件、引文落点、证据关系与论断力度。交付物是逐段可直接替换的成稿 + 保真核对表，而不是泛泛的润色建议。

- **适用对象与场景**：带编号标记（E01…，黄色高亮定位问题）的 Word 科研稿件，含作者编辑要求、原生批注、表格与锁定范围；中英文稿件皆适用（英文案例按英文改）。
- **典型输入**：`input.json`（`case_id`、`material.path` 指向 `.docx`、`case_specific_instruction`）+ 公共 `task-instruction.txt` / `output-requirements.md`；Word 正文、表格与批注。
- **期望产出**：`/app/output/result.json`（统一外层字段 `case_id / result / evidence / status / uncertainties`），`result` 内为八段 `rewrites[]`（原句、可替换成稿、改动说明、保护点）与 `fidelity_checklist[]`（原稿要点→改稿要点、事实/证据/强度三判、待复核、备注），`evidence[]` 逐段对应位置。
- **明确不处理**：未编号段落（不在编辑范围，一字不改）；锁定段（批注/正文要求逐字保留者不改）；不替作者新增数据、文献或结论；不把计划、解释、构造示例写成已完成研究；不修改题面或重排整篇结构。
- **为什么值得做**：科研写作中“去 AI 味”最常出的事故不是没改漂亮，而是改丢了限定、改错了引文归属、把“拟开展”写成“已发现”。本任务把“表达改善”与“保真”同时列为硬目标，正好需要一个可核对、可复现、带机检闸门的流程，而不是一次性润色。

# 好作品

**一句话设计**：脚本负责“可精确定位的机械工作”（读 Word、抽编号/高亮/批注/锁定、算数字与引文与词表差异、判状态与结构），模型只负责必须用语义判断的工作（诊断 AI 特征、改写、确认 review 项）；每一步都有可复现的命令与落盘产物。

**入口与分工（M01）**

| 文件 | 职责 |
|---|---|
| `SKILL.md`（122 行） | 入口：硬约束/红线 → 输入与脚本定位 → 五步流程 → 六类 AI 特征诊断表 → 改写手法库 → 保真六查 → result schema → 公开案例检查清单 → 异常降级 → 已知限制 |
| `scripts/docx_probe.py` | Step 0：纯标准库 zipfile+XML 读 `.docx`——段落、黄色高亮 spans、`E01..` 编号段、原生批注（`word/comments.xml` 并关联到段落）、表格、作者要求段落、锁定提示；校验 `material.sha256`；`--auto` 自动定位 `input.json` 与 docx；输出 `case_index.json` 并 `--emit-skeleton` 落 `result.json` 骨架（原句已填） |
| `scripts/fidelity_check.py` | Step 4：结构校验（统一字段/状态原因/case_id/编号段齐全/越界/核对表齐全/原样保留须有理由）+ 逐段机检（数字、统计量、单位、引文锚点、否定极性、强度/对冲词、条件模式、计划 vs 完成状态、长度比、锁定段逐字）→ `pass / review / fail`，`--emit-into` 回写 `validator` |
| `scripts/selftest.py` | 运行时在临时目录合成一个 `.docx`（不随包发二进制），端到端自测 probe + check：正例 + 18 个负例 + 4 个异常项；退出码恒 0，判据看 `SELFTEST_RESULT` |
| `references/rules.md` | 规则展开：评分对齐、诊断表（含中英误伤提醒）、手法库与合成示例、保护点→机检代码映射表、八条红线、公开案例检查清单 |
| `examples/` | `example-case.json` / `example-index.json` / `example-result.json`：同一合成样例的真实运行产物，均标「合成示意，非正式答案」 |
| `RUN_RECORD.md` | M02 运行记录：输入、配置、过程、输出、证据、缺失、状态（含命令与真实输出摘要） |
| `README.md` | 使用说明：依赖、目录、输入输出、快速上手、自检、FAQ、限制、失败处理、复用、版本 |

**主要步骤与判断规则**

1. **Step 0 探测落骨架**：一条命令完成“找 input.json → 找 docx → 抽编号/高亮/批注/锁定 → 校验哈希 → 落骨架”；哈希不符写 `uncertainties`，不阻断。
2. **Step 1 只读诊断**：按 `case_index.json` 读每段原句、黄色高亮片段、批注、锁定提示、作者要求；给每段定一个主要 AI 特征（套话表态/同义反复/机械结构/过度对冲与拔高/名词化被动/元话语）与 1–2 个手法（压缩/具体化/拆句重排/去元话语/换体），并列出保护点。
3. **Step 2 逐段改写**：只在目标段内改；原句已清楚则原样保留并写理由（对应 C01 E01 例外）；每段口算保真六查。
4. **Step 3 写全字段**：`rewrites[]` + `fidelity_checklist[]` + `evidence[]` + `uncertainties`。
5. **Step 4 机检定稿**：`fail` 必改；`review` 逐条确认，确属必要改写写进 `uncertainties.pending_review`；最多 2 轮，修不动的如实记录。
6. **Step 5 交付呈现**：最终回复按“逐段替换稿 + 保真核对表 + 验证状态”三块给出，不只交脚本结果。

**如何调用并复用到新案例**：换案例只需替换 `input.json` 与 Word；`python3 scripts/docx_probe.py --auto --out-dir /app/work --emit-skeleton /app/output/result.json` 自动适配新案例的 `case_id`、段落数、编号段（含 E09）、语言与批注；`fidelity_check.py` 的目标清单来自 `case_index.json`，不硬编码 E01–E08；预算/异常/降级写在 SKILL §0/§8；全流程零第三方依赖、仅 `python3`。

# 好效果

**做过的验证（全部实际跑过，可复现）**

1. **运行时合成 `.docx` 的端到端自检**（`python3 scripts/selftest.py`）：**29 PASS / 0 FAIL**。样例含 8 个黄色高亮编号段（中英混合）、1 条原生批注（锁定 E06）、1 张表格、1 个作者要求段、未编号只读段、`p < 0.05` 与 `95% CI` 等统计量。覆盖：
   - 正例链路：probe 找到 E01–E08、8/8 高亮 spans、批注关联 + 锁定提示、表格与作者要求识别、骨架 8 段原句已填；`fidelity_check` 在正例改写上 `verdict=pass`、8/8 段通过；
   - 18 个负例各自命中预期代码：删数字、改数字、删引文、加引文、加高强度词、删对冲词（review）、删计划标记、越界改写 E09、缺段 E08、改锁定段、原样返回无理由、过度压缩、加否定、丢否定、缺核对表、partial 无原因、丢条件（review）、丢单位；
   - 4 个异常项：result 不存在 → rc=0 且 verdict=fail；probe 找不到 case → rc=0；`--emit-into` 回写 `validator`；参数错误 → rc=0。
2. **合成样例的真实产物**（`examples/`）：`docx_probe` 在 `X01_demo.docx` 上抽出 `paragraphs=11, tables=1, targets=8, comments=1, author_notes=1, locked_paragraphs=1`；好改写经 `fidelity_check --emit-into` 得 `verdict=pass, targets=8, pass=8, review=0, fail=0`，见 `example-index.json` 与 `example-result.json`。
3. **`--auto` 嵌套目录发现**：在 `cases/C01/input.json` + `materials/C01_demo.docx` 结构下不传 `--case` 也正确命中，并在声明哈希不一致时给出 `sha256_match=false` 与说明。
4. **异构 Word 健壮性**：对另一份独立制作的真实样式 `.docx`（5 段、3 个编号 E01–E03、其中 1 段黄色高亮）运行 `docx_probe.py`，无异常退出并正确抽出 3 个目标与高亮片段。

**结果如何**

- 与 v1 相比，交付物从「只有结构检查、不读 Word、无核对表规则、无 SUBMISSION/M02」变为「能读 Word 并确定性定位目标与锁定段、逐段机检保真、有规则的改写流程、有可复现的 M02 运行记录」；机检能把 v1 完全发现不了的 18 类错误（数字/引文/否定/强度/状态/锁定/越界等）判成 `fail` 或 `review`。
- 公开题面中固定案例的 Word 本体未随可下载数据提供（`input.json` 只给路径与 SHA-256），因此上述验证全部基于**自建合成样例**，没有也不宣称在 C01–C03 上取得任何分数或结果；`RUN_RECORD.md` 如实记录缺项。

**仍会失败或有限制**

- 机检只覆盖可精确定位的字面成分；同义改写、因果/外推、引文归属是否被挪给另一命题、观测 vs 解释的区分，仍需模型按 SKILL §5 语义复核，脚本不能替代。
- 词表式判断存在误报/漏报：如“无”在“无人机/无机”中已排除但词表不可能穷尽；`review` 需逐条确认。
- 锁定提示为启发式（含“锁定/逐字/不得修改/keep verbatim”等字样或批注）；仅凭语义要求锁定而无这些字样的段落需模型读批注后自行遵守。
- 不含运行时 A/B 消融自测：本题 V 由评测方配对运行判定，包内不预置任何 A/B 运行结果或分数。
- 执行效果受运行模型与预算约束：超出 64 请求/900 秒预算时按 SKILL §0.5 降级为 partial 并如实标注。
