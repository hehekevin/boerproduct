# 好任务

**面向的任务**：科研写作中的「保真改写」——编辑已圈定需要处理的 AI 式科研段落，要求把指定句段改得真正更好（重组句内信息、压缩无效重复、把抽象表态落到具体命题、去掉元话语与机械结构），同时保住原有事实、条件、引文落点、证据关系与论断力度。交付物是逐段可直接替换（粘贴）的成稿 + 保真核对表，而不是泛泛的润色建议。

- **适用对象与场景**：带编号标记（E01…，黄色高亮定位问题）的 Word 科研稿件，含作者编辑要求、原生批注、表格与锁定范围；中英文稿件皆适用（英文案例按英文改）。输入可能是单案例目录，也可能是并排多个案例（C01/C02/C03）的根目录。
- **典型输入**：`input.json`（`case_id`、`material.path` 指向 `.docx`、`case_specific_instruction`）+ 公共 `task-instruction.txt` / `output-requirements.md`；Word 正文、表格与批注。
- **期望产出**：`/app/output/result.json`（统一外层字段 `case_id / result / evidence / status / uncertainties`），`result` 内为八段 `rewrites[]`（原句、可替换成稿、改动说明、保护点）与 `fidelity_checklist[]`，`evidence[]` 逐段对应位置。
- **明确不处理**：未编号段落（不在编辑范围，一字不改）；锁定段（批注/正文要求逐字保留者不改）；不替作者新增数据、文献或结论；不把计划、解释、构造示例写成已完成研究；不修改题面或重排整篇结构。
- **为什么值得做**：科研写作中“去 AI 味”最常出的事故不是没改漂亮，而是改丢了限定、改错了引文归属、把“拟开展”写成“已发现”；而另一种失败是过于保守——只敢删一两个字，表达没真的变好。本任务把“表达改善”与“保真”同时列为硬目标，正好需要一个可核对、可复现、带机检闸门的流程。

# 好作品

**一句话设计**：脚本负责“可精确定位的机械工作”（按案例编号读 Word、抽编号/高点/批注/锁定、算数字与引文与词表差异、判状态与结构、抓编号前缀），模型只负责必须用语义判断的工作（诊断 AI 特征、改写、确认 review 项）；指令取「先列锚点再大胆改」的平衡，每一步都有可复现的命令与落盘产物。

**入口与分工（M01）**

| 文件 | 职责 |
|---|---|
| `SKILL.md`（90 行，precheck 口径） | 入口：硬约束/红线（含「先保锚点再动手改」「只写可粘贴正文」）→ 输入与脚本定位 → 五步流程（Step 0 必须 `--case-id`）→ 六类 AI 特征诊断表 → 手法与 1 个带数字/引文/对冲的合成示范 → 保真六查 → result schema → 公开案例检查清单 → 异常降级 → 已知限制 |
| `config.json` | 默认配置：`language=auto`、`genre=research_manuscript`、只改编号段/未编号段只读/锁定段逐字、每段至少 1 处改善且可粘贴无前缀、作者要求优先级（Word 批注 > 作者要求 > `case_specific_instruction` > common > 本文件）、输出字段与预算 |
| `scripts/docx_probe.py`（v3.0） | Step 0：纯标准库 zipfile+XML 读 `.docx`——段落、黄色高亮 spans、`E01..` 编号段、原生批注并关联段落、表格、作者要求段、锁定提示；校验 `material.sha256`；`--case-id C01|C02|C03|P01` 选定案例，候选清单写 `case_candidates`，多个候选时 `ambiguous=true` 并在 `notes` 明示，编号无匹配也明示；`--auto` 按 env → cwd → 显式路径提示推断；docx 宽松搜索只在 sha256 或同名匹配时接受；输出 `case_index.json` 与 `--emit-skeleton` 骨架（`changelog` 记 `case_path` 与 `docx_sha256` 前 16 位） |
| `scripts/fidelity_check.py`（v3.0） | Step 4：结构校验（统一字段/状态原因/case_id/编号段齐全/越界/核对表齐全/原样保留须有理由）+ 逐段机检（数字、统计量、单位、引文锚点、否定极性、强度/对冲词、条件模式、计划 vs 完成状态、长度比、锁定段逐字）+ 编号前缀处理（`strip_id_prefix` 先剥离 `【E0X】`/`E0X ` 再比对，带前缀记 review `id_prefix_in_rewrite`）→ `pass / review / fail`；`--index` 缺省 `--case` 时按 `index.case_path` 定位案例；`--emit-into` 回写 `validator`；退出码恒 0 |
| `scripts/selftest.py` | 运行时在临时目录合成两个 `.docx`（X01 八段+批注锁定+表格；P02 五段无锁定，同处多案例根目录），端到端自测：正例 6+1、负例 18、前缀 2、选案/定位 5、异常 4 = **36 项** |
| `references/rules.md` | 规则展开：评分对齐、诊断表、手法库、保护点→机检代码、红线、公开案例检查清单、v3 选案与编号前缀规则、维护记录 |
| `examples/` | `example-case.json` / `example-index.json` / `example-result.json`：同一合成样例的真实运行产物（rewrite 无编号前缀、validator 3.0），均标「合成示意，非正式答案」 |
| `RUN_RECORD.md` | M02 运行记录：输入、配置（含执行模型与随机设置记录位）、过程、输出、证据、缺失、状态 |
| `README.md` | 使用说明：依赖、目录、输入输出、快速上手、自检、FAQ、限制、失败处理、复用、版本 |

**主要步骤与判断规则**

1. **Step 0 选案 + 探测落骨架**：一条命令完成“按 `--case-id` 找 input.json → 找 docx（sha256/同名校验）→ 抽编号/高亮/批注/锁定 → 校哈希 → 落骨架”；候选不明写 `ambiguous` 与 notes，哈希不符写 `uncertainties`，不阻断。
2. **Step 1 只读诊断**：按 `case_index.json` 读每段原句、高亮片段、批注、锁定提示、作者要求；每段定 1 个主要 AI 特征与 1–2 个手法，列保护点。
3. **Step 2 先列锚点再改写**：先把数字/单位/引文/否定/强度/状态写下来，再删套话元话语、并重复、具体化、拆句、换体；默认每段至少 1 处可指出的改善，仅原句已清楚（C01 E01）才原样保留 + 理由；只有动锚点才能改顺时保留更接近原句并标 `pending_review`。
4. **Step 3 写全字段**：`rewrite` 只写可粘贴正文（无编号前缀）；`rewrites[]` + `fidelity_checklist[]` + `evidence[]` + `uncertainties`；保留 `changelog` 的 `docx_sha256`。
5. **Step 4 机检定稿**：`fail` 必改；`review` 逐条确认，确属必要改写写进 `uncertainties.pending_review`；最多 2 轮，修不动的如实记录。
6. **Step 5 交付呈现**：最终回复按“逐段替换稿 + 保真核对表 + 验证状态”三块给出，并写 `docx_sha256` 前 12 位。

**如何调用并复用到新案例**：换案例只需替换 Word，并把 `--case-id` 设为该案例编号（或让目录/环境给出提示）；`docx_probe` 自动适配 `case_id`、段落数、编号段（含 E09）、语言与批注；`fidelity_check.py` 的目标清单来自 `case_index.json`，不硬编码 E01–E08；预算/异常/降级写在 SKILL §0/§8；全流程零第三方依赖、仅 `python3`。

# 好效果

**做过的验证（全部实际跑过，可复现）**

1. **运行时合成两个 `.docx` 的端到端自检**（`python3 scripts/selftest.py`）：**36 PASS / 0 FAIL**。X01 含 8 个黄色高亮编号段（中英混合）、1 条原生批注（锁定 E06）、1 张表、1 个作者要求段、未编号只读段、`p < 0.05` 与 `95% CI`；P02 为 5 段湿地样例，与 X01 同处一个多案例根目录。覆盖：
   - 正例链路：probe 找到 E01–E08、8/8 高亮 spans、批注关联 + 锁定提示、表格与作者要求识别、骨架 8 段原句已填；`fidelity_check` 在正例改写上 `verdict=pass`、8/8 通过；
   - 18 个负例各自命中预期代码：删数字、改数字、删引文、加引文、加高强度词、删对冲词（review）、删计划标记、越界 E09、缺段 E08、改锁定段、原样返回无理由、过度压缩、加否定、丢否定、缺核对表、partial 无原因、丢条件（review）、丢单位；
   - 2 个前缀项：改稿带 `【E01】`（PX1）或 `E01 `（PX2）→ `verdict=review`、`id_prefix_in_rewrite`，且比对时前缀已被剥离，不产生误报的 `number_missing` 等；
   - 5 个选案/定位项：S1 多案例根目录 `--case` 报 `ambiguous=true` 且 notes 含「候选」；S2 `--case-id P02` 选中 P02（5 段）；S3 cwd 位于 P02 时 `--auto` 推断出 P02；S4 `--case-id C09` 无匹配 → rc=0 且 notes 含「未匹配」；S5 只给 index 不传 `--case` → `fidelity_check` 凭 `index.case_path` 定位 P02，正例 `pass 5/5`；
   - 4 个异常项：result 不存在 → rc=0 且 verdict=fail；probe 找不到 case → rc=0；`--emit-into` 回写 `validator`；参数错误 → rc=0。
2. **合成样例的真实产物**（`examples/`）：`docx_probe --case-id X01` 在 `X01_demo.docx` 上抽出 `paragraphs=11, tables=1, targets=8, comments=1, author_notes=1, locked_paragraphs=1`；好改写经 `fidelity_check --emit-into` 得 `verdict=pass, targets=8, pass=8, review=0, fail=0`，`validator.version=3.0`；`examples/example-result.json` 的 `rewrite` 全部为无编号前缀的可粘贴正文。
3. **实测修复 v2 的三处缺陷**：多案例根目录 / cwd 场景不再静默选错（v2 在本机曾出现 `--auto --case <双案例根>` 静默选 C01、cwd 扫描命中无关 case.json 导致 `docx not found`；v3 由 S1–S5 覆盖）；带前缀改稿由「无提示」变为 `id_prefix_in_rewrite`；指令与示范的保守倾向改为「先保锚点再大胆改」。
4. **异构 Word 健壮性**：对另一份独立制作的真实样式 `.docx`（5 段、3 个编号 E01–E03、其中 1 段黄色高亮）运行 `docx_probe.py`，无异常退出并正确抽出 3 个目标与高亮片段。

**结果如何**

- 与 v1 相比：交付物从「只有结构检查、不读 Word、无核对表规则、无 SUBMISSION/M02」变为「能按案例编号确定性定位目标与锁定段、逐段机检保真、有规则且敢改的改写流程、有可复现的 M02 运行记录」。
- 与 v2（平台 69.6667，低于 v1 的 71.3333）相比：v3 定点修复复盘确认的三处缺陷（多案例选案静默、改稿编号前缀、保守激励压低改写力度），并把「可直接粘贴」写进约束与机检；SKILL 由 122 行压到 90 行（precheck 口径）、自检由 29 项扩到 36 项、新增 `config.json`。
- 公开题面中固定案例的 Word 本体未随可下载数据提供（`input.json` 只给路径与 SHA-256），因此上述验证全部基于**自建合成样例**，没有也不宣称在 C01–C03 上取得任何分数或结果；`RUN_RECORD.md` 如实记录缺项。

**仍会失败或有限制**

- 机检只覆盖可精确定位的字面成分；同义改写、因果/外推、引文归属是否被挪给另一命题、观测 vs 解释的区分，仍需模型按 SKILL §5 语义复核，脚本不能替代。
- 词表式判断存在误报/漏报；`review` 需逐条确认。案例编号推断只在多候选且路径/env 含 `C0x/P0x` 段时生效，命名不带编号的目录需显式 `--case-id`。
- 锁定提示为启发式；仅凭语义要求锁定而无这些字样的段落需模型读批注后自行遵守。
- 不含运行时 A/B 消融自测：本题 V 由评测方配对运行判定，包内不预置任何 A/B 运行结果或分数。
- 执行效果受运行模型与预算约束：超出 64 请求/900 秒预算时按 SKILL §0.8 降级为 partial 并如实标注。
