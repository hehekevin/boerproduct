# faithful-rewrite-ai-style（v3）— 科研写作·保真改写 Skill

把编辑圈定的 AI 式科研段落改得更好（重组信息、压缩重复、把抽象表态落到具体命题、去元话语/机械结构），同时保住原有事实、数字、单位、条件、引文落点、证据关系与论断力度；只改编号段落，逐段交付可直接粘贴的成稿 + 保真核对表。

> v3 定位：**先保锚点、再动手改；选案不静默、成稿可粘贴**。针对 v2（平台 69.6667）实测出的三处缺陷做定点修复：
> ① 多案例目录下探测脚本会静默选中第一个案例 → 新增 `--case-id`、歧义报告（`ambiguous` / `case_candidates` / `notes`）与 docx 匹配收紧；
> ② 改稿误带 `【E0X】` / `E0X ` 编号前缀，与「可直接粘贴」冲突 → 检查器忽略前缀并给出 `id_prefix_in_rewrite`（review），SKILL 明确「只写可粘贴正文」；
> ③ 指令过度保守压低改写力度 → SKILL 翻转为「每段至少 1 处可指出的改善；仅原句已清楚（C01 E01）才原样保留 + 理由」，并加 1 个带数字/引文/对冲的高质量合成示范、新增 `config.json`、SKILL 压到 90 行（precheck 口径）。
> 脚本仍全部零第三方依赖、退出码恒 0。

## 1. 目录结构

```
submission/
├── SKILL.md                 入口：硬约束 / 五步流程 / 诊断表 / 示范 / 保真六查 / schema / 异常降级（90 行，precheck 口径）
├── config.json              默认配置：语言/体裁/锁定范围/作者要求优先级/预算（被批注与输入文件覆盖）
├── SUBMISSION.md            提交说明：好任务 / 好作品 / 好效果
├── RUN_RECORD.md            M02 运行记录（输入、配置、过程、输出、证据、缺失、状态）
├── README.md                本文件
├── worklog.md               版本与开发留档
├── GITHUB_URL.txt           GitHub 公开链接（第一行）
├── references/rules.md      规则展开：诊断表、手法库、保护点→机检代码、红线、案例清单、v3 选案与前缀规则
├── scripts/
│   ├── docx_probe.py        Step 0：读 .docx → case_index.json + result.json 骨架（`--case-id` + 歧义报告）
│   ├── fidelity_check.py    Step 4：结构校验 + 逐段保真机检 → pass/review/fail（去前缀、按 index 定位案例）
│   └── selftest.py          运行时合成两个样例 .docx 的端到端自测（36 项）
└── examples/
    ├── example-case.json    合成样例输入契约（示意）
    ├── example-index.json   合成样例探测输出（示意）
    └── example-result.json  合成样例定稿 + validator 3.0（示意）
```

## 2. 依赖与安装

- 运行时：`python3`（3.8+，仅标准库：`zipfile`、`xml.etree.ElementTree`、`json`、`re`、`argparse`）；无第三方包、无联网。
- 安装：Harbor 把本包挂到 `/skills/weekly-skill`；本地复现只需保持 `scripts/` 同目录。
- 脚本定位（校验式，避免 `find|head` 空结果静默降级）：
  ```bash
  SK="/skills/weekly-skill"; [ -f "$SK/scripts/docx_probe.py" ] || SK=$(dirname "$(dirname "$(find /skills /app -maxdepth 6 -type f -name docx_probe.py 2>/dev/null | head -1)")"); [ -d "$SK/scripts" ] || SK=/skills/weekly-skill
  ```

## 3. 输入与输出

| 项 | 说明 |
|---|---|
| 输入 | `input.json`（`case_id`、`material.path` 相对 input.json、`case_specific_instruction`）；公共 `common/task-instruction.txt`、`common/output-requirements.md`；Word 正文/表格/原生批注 |
| 中间产物 | `/app/work/case_index.json`（`case_id`、`case_path`、`ambiguous`、`case_candidates`、`docx_sha256`、`sha256_match`、targets 原句/高亮 spans/批注/锁定提示、author_notes、locked_paragraphs、tables、notes）、`/app/work/fidelity_check.json` |
| 输出 | `/app/output/result.json`：`case_id`、`status`、`result.rewrites[]`、`result.fidelity_checklist[]`、`evidence[]`、`uncertainties{summary,pending_review,missing}`、`validator{verdict,counts}`、`changelog`（含 `case_path`、`docx_sha256` 前 16 位） |

结果 JSON 关键字段：

- `rewrites[]`：`id`、`original`、`rewrite`（可直接粘贴的正文，**不带编号前缀**）、`change_note`、`features_fixed`、`guard_points`、`location`
- `fidelity_checklist[]`：`id`、`fact_preserved`、`evidence_preserved`、`strength_preserved`、`pending_review`、`note`

## 4. 快速上手（四步命令）

```bash
# Step 0 指定案例编号，探测 Word、抽编号/高亮/批注/锁定、校验哈希、落骨架
python3 "$SK/scripts/docx_probe.py" --auto --case-id C01 --out-dir /app/work --emit-skeleton /app/output/result.json

# Step 1–3 读 /app/work/case_index.json，按 SKILL §3–§6 逐段改写并写全 result.json（含核对表与证据）

# Step 4 机检定稿（fail 必改，review 逐条确认）；案例路径默认取 index 的 case_path
python3 "$SK/scripts/fidelity_check.py" --result /app/output/result.json --index /app/work/case_index.json --emit-into
```

`--case-id` 用于多案例根目录：`C01/C02/C03`（开发案例 `P01`）。不给时脚本会按环境变量与 cwd 路径提示推断，仍有歧义则在 `notes` 报告「发现 N 个候选案例…」并置 `ambiguous=true`，绝不静默。`--case` 可传文件或目录；`fidelity_check` 的 `--case` 可省略（取 index 的 `case_path`），需手工指定时加 `--case "$CASE_JSON"`。

## 5. 最小自检清单（逐条实测通过）

```bash
python3 scripts/selftest.py          # 期望最后两行：SUMMARY: 36 PASS / 0 FAIL ；SELFTEST_RESULT: PASS
python3 -m py_compile scripts/docx_probe.py scripts/fidelity_check.py scripts/selftest.py
python3 scripts/fidelity_check.py --result examples/example-result.json --case examples/example-case.json --index examples/example-index.json --out /tmp/rep.json
```

- `selftest.py` 覆盖 36 项：正例链路 6 项（P0–P5）+ 正例定稿 1 项（N0）+ 18 个负例 + 2 个编号前缀项（PX1 `【E01】`、PX2 `E01 ` → review `id_prefix_in_rewrite`）+ 5 个选案/定位项（S1 多案例根目录 `ambiguous` + 候选提示、S2 `--case-id P02` 选中 5 段案例、S3 cwd 位于 P02 时 `--auto` 推断、S4 `--case-id C09` 无匹配明示、S5 仅凭 index 定位 P02 正例 5/5）+ 4 个异常项（result 不存在、probe 找不到 case、`--emit-into`、参数错误）。
- 负例清单与对应机检代码见 `references/rules.md` §4 与 `SUBMISSION.md`「好效果」。

## 6. FAQ

1. **目录里有多个案例怎么办？** 给 `--case-id C01`（或 C02/C03/P01）。没给且扫到多个候选时，`case_index.json` 会写 `ambiguous=true`、`case_candidates` 与 notes 提示，按提示重跑即可；写到某编号却找不到时报「未匹配任何候选」并回退首个候选，同时在 notes 说明。
2. **找不到 docx 或编号段？** `docx_probe` 先按 `material.path` 精确匹配（sha256 或同名才算数），再在同目录/上级/`/input` 宽松找；仍找不到会打印 `notes`，此时按 SKILL §8 手读 `word/document.xml` 或写 `status=input_error`，不得编造正文。
3. **改稿要不要带 `【E01】`？** 不带。编号由 `id` 字段承担；检查器会先剥掉 `【E0X】`/`E0X ` 前缀再比对（不误罚），但带前缀会得 `id_prefix_in_rewrite` 提示，因为交付要求「可直接粘贴」。
4. **`review` 必须改吗？** 不必。`review` 是“请核对”（对冲词、条件、长度比、前缀等）；确属必要改写且保真，就在 `uncertainties.pending_review` 写明理由；拿不准就修回更接近原句。
5. **原句已经很好（如 C01 E01）怎么办？** 原样保留并在 `change_note` 写理由（`pending_review=false`）；其他段默认都要有可指出的改善（删套话/元话语、并重复、具体化、拆句），删不动锚点时可轻改（如仅删“已有”“值得注意的是”）。
6. **锁定段是什么？** Word 批注或正文要求“逐字/不得修改/keep verbatim”的段落；`docx_probe` 从正文与 `word/comments.xml` 识别为 `locked_hint`，`fidelity_check` 要求原文逐字仍在改稿中（`locked_changed` = fail）。
7. **英文案例怎么处理？** 语言跟随原稿：英文案例输出英文改写，保留术语、引文体例（如 `(Smith et al., 2022)`）与对冲/否定；机检词表同时覆盖中英。
8. **可以改未编号段落吗？** 不可以。`out_of_scope` 直接 fail；跨段搬运句子同样不允许。

## 7. 已知限制

- 机检是字面级：数字、单位、统计量、引文锚点、否定词表、强度/对冲词表、条件模式、计划/完成标记、长度比、编号前缀、锁定段、结构。不能判断因果/外推/引文归属是否被挪给另一命题、同义改写是否等义——由 SKILL §5 语义六查与模型复核承担。
- 词表存在误报漏报（否定词表已排除“无人机/无机/无线”等，不可穷尽）；`cwd`/环境变量推断案例编号只在多候选时启用，路径里没有 `C0x/P0x` 段时不生效。
- 锁定识别依赖“锁定/逐字/不得修改/keep verbatim”等字样或批注；只靠语义暗示的锁定需模型读上下文遵守。
- 无运行时 A/B 消融：V 由评测方配对运行判定，包内不预置分数或 A/B 结果。
- `examples/` 为合成示意（虚构），不是任何固定案例的答案；包内不含 `.docx` 等二进制。

## 8. 失败处理

| 场景 | 处置 | 机检代码 |
|---|---|---|
| result.json 不可读 | 退出码仍 0，`verdict=fail`，先落可解析 JSON | `result_unreadable` |
| case_id 不一致 / 缺统一字段 | 修正后重跑 | `case_id_mismatch` / `missing_field` |
| 段缺失 / 越界 / 缺核对表 | 补齐或删除越界项 | `target_missing` / `out_of_scope` / `checklist_missing` |
| 数字·单位·引文·否定·状态·强度被改坏 | 必改回（`fail`） | `number_*` / `unit_*` / `citation_*` / `negation_*` / `plan_status_lost` / `done_added` / `strength_added` |
| 对冲词、条件、长度比变化 | 逐条核对，写入 `pending_review` 或修回（`review`） | `hedge_*` / `condition_*` / `too_short` / `too_long` |
| 改稿带编号前缀 | 去掉前缀（`review`，比对时已忽略） | `id_prefix_in_rewrite` |
| 锁定段被改 | 恢复逐字原文 | `locked_changed` |
| 预算不足/中断 | 已改保留，未改标 `pending_review`，`status=partial` | — |

## 9. 复用与扩展

- **换案例**：只换 `input.json` 与 Word；`--case-id` 或自动推断定位案例；脚本按 `case_index.json` 的 targets 自适应（E01–E08、E09 或其它编号均适用），无需改代码。
- **改默认策略**：调 `config.json`（语言、体裁、锁定范围、作者要求优先级、预算）；作者要求与批注始终优先。
- **扩词表/规则**：`fidelity_check.py` 顶部常量（`UNITS`、`ZH_HEDGE`、`COND_PATTERNS`、`PLAN_ZH`、`ID_PREFIX_RE` 等）与 `references/rules.md` 同步维护；新增规则同时补 `selftest.py` 用例。
- **评委/同事复现**：`python3 scripts/selftest.py` 一条命令即可（不依赖网络、不依赖外部文件）。

## 10. 版本与来源

| 版本 | 日期 | 变更 | 平台 attempt / 分 |
|---|---|---|---|
| v1 | 2026-12-04 | 最小版：SKILL + 结构校验 `fidelity_check.py` + 示例 | 141610（xingyao，workbuddy-agent+glm-5.3-flash）= 71.3333 |
| v2 | 2026-12-20 | +docx_probe（Word 高亮/批注/编号/锁定/表格/哈希）+保真机检 8 类规则+references/rules.md+合成样例 selftest（29 项）+SUBMISSION.md+RUN_RECORD.md；SKILL 122 行 | 173141（xingyao，同上）= 69.6667（低于 v1，故有 v3） |
| v3 | 2026-12-21 | 修多案例选案静默（`--case-id`/`ambiguous`/`case_candidates`/docx 收紧）+去编号前缀（`strip_id_prefix` + `id_prefix_in_rewrite`）+激励翻转（先保锚点再大胆改）+1 个高质量合成示范+`config.json`+SKILL 压到 90 行+selftest 36 项（含 PX1–PX2、S1–S5）+index 定位案例 | 待提交 |

- 本包内容全部为原创文本与标准库代码；`examples/` 与 `RUN_RECORD.md` 中的样例均为自建合成数据（虚构）。
- 公开题面：科研写作｜保真改写：AI 特征如何改得更好（challenge `ai-e194e609`）。
