# faithful-rewrite-ai-style（v2）— 科研写作·保真改写 Skill

把编辑圈定的 AI 式科研段落改得更好（重组信息、压缩重复、把抽象表态落到具体命题、去元话语/机械结构），同时保住原有事实、数字、单位、条件、引文落点、证据关系与论断力度；只改编号段落，逐段交付可直接替换的成稿 + 保真核对表。

> v2 定位：**让脚本做能精确定位的机械事，让模型只做必须用语义判断的事**。新增 Word 探测（段落/黄色高亮/编号 E01../原生批注/表格/锁定提示/sha256）、逐段保真机检、规则库与 M02 运行记录；脚本全部零第三方依赖、退出码恒 0。

## 1. 目录结构

```
submission/
├── SKILL.md                 入口：硬约束 / 五步流程 / 诊断表 / 保真六查 / schema / 异常降级（122 行）
├── SUBMISSION.md            提交说明：好任务 / 好作品 / 好效果
├── RUN_RECORD.md            M02 运行记录（输入、配置、过程、输出、证据、缺失、状态）
├── README.md                本文件
├── worklog.md               版本与开发留档
├── GITHUB_URL.txt           GitHub 公开链接（第一行）
├── references/rules.md      规则展开：诊断表、手法库（合成示例）、保护点→机检代码、红线、案例清单
├── scripts/
│   ├── docx_probe.py        Step 0：读 .docx → case_index.json + result.json 骨架
│   ├── fidelity_check.py    Step 4：结构校验 + 逐段保真机检 → pass/review/fail
│   └── selftest.py          运行时合成样例 .docx 的端到端自测（29 项）
└── examples/
    ├── example-case.json    合成样例输入契约（示意）
    ├── example-index.json   合成样例探测输出（示意）
    └── example-result.json  合成样例定稿 + validator（示意）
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
| 中间产物 | `/app/work/case_index.json`（targets 原句/高亮 spans/批注/锁定提示、author_notes、locked_paragraphs、tables）、`/app/work/fidelity_check.json` |
| 输出 | `/app/output/result.json`：`case_id`、`status`、`result.rewrites[]`、`result.fidelity_checklist[]`、`evidence[]`、`uncertainties{summary,pending_review,missing}`、`validator{verdict,counts}` |

结果 JSON 关键字段：

- `rewrites[]`：`id`、`original`、`rewrite`（可直接替换）、`change_note`、`features_fixed`、`guard_points`、`location`
- `fidelity_checklist[]`：`id`、`fact_preserved`、`evidence_preserved`、`strength_preserved`、`pending_review`、`note`

## 4. 快速上手（四步命令）

```bash
# Step 0 探测 Word、抽编号/高亮/批注/锁定、校验哈希、落骨架
python3 "$SK/scripts/docx_probe.py" --auto --out-dir /app/work --emit-skeleton /app/output/result.json

# Step 1–3 读 /app/work/case_index.json，按 SKILL §3–§6 逐段改写并写全 result.json（含核对表与证据）

# Step 4 机检定稿（fail 必改，review 逐条确认）
python3 "$SK/scripts/fidelity_check.py" --result /app/output/result.json --case /app/work/../input.json \
    --index /app/work/case_index.json --emit-into
```

`--case` 也可传目录（自动找 `input.json`/`case.json`），缺省时脚本会在 `/input` 下自动发现。

## 5. 最小自检清单（逐条实测通过）

```bash
python3 scripts/selftest.py          # 期望最后两行：SUMMARY: 29 PASS / 0 FAIL ；SELFTEST_RESULT: PASS
python3 -m py_compile scripts/docx_probe.py scripts/fidelity_check.py scripts/selftest.py
python3 scripts/fidelity_check.py --result examples/example-result.json --case examples/example-case.json --out /tmp/rep.json
```

- `selftest.py` 覆盖：正例链路 6 项 + 正例定稿 1 项 + 18 个负例（删/改数字、删/加引文、加高强度、删对冲、删计划标记、越界 E09、缺段、改锁定段、原样返回无理由、过度压缩、加否定、丢否定、缺核对表、partial 无原因、丢条件、丢单位）+ 4 个异常项（result 不存在、probe 找不到 case、`--emit-into`、参数错误）。
- 负例清单与对应机检代码见 `references/rules.md` §4 与 `SUBMISSION.md`「好效果」。

## 6. FAQ

1. **找不到 docx 或编号段？** `docx_probe --auto` 会按 `material.path`、`materials/`、同目录向上、`/input` 逐级查找并校验 sha256；仍找不到会打印 `notes`，此时按 SKILL §8 手读 `word/document.xml` 或写 `status=input_error`，不得编造正文。
2. **`review` 必须改吗？** 不必。`review` 是“请核对”的提示（如对冲词、条件模式、长度比变化）；确属必要改写且保真，就在 `uncertainties.pending_review` 写明理由；拿不准就修回更接近原句。
3. **原句已经很好（如 C01 E01）怎么办？** 原样保留并在 `change_note` 写理由（`pending_review=false`）；`fidelity_check` 会把“原样返回但无理由”判 `kept_without_reason`。
4. **锁定段是什么？** Word 批注或正文要求“逐字/不得修改/keep verbatim”的段落；`docx_probe` 从正文与 `word/comments.xml` 识别为 `locked_hint`，`fidelity_check` 要求原文逐字仍在改稿中（`locked_changed` = fail）。
5. **英文案例怎么处理？** 语言跟随原稿：英文案例输出英文改写，保留术语、引文体例（如 `(Smith et al., 2022)`）与对冲/否定；机检词表同时覆盖中英。
6. **可以改未编号段落吗？** 不可以。`out_of_scope` 会直接 fail；跨段搬运句子同样不被允许。

## 7. 已知限制

- 机检是字面级：数字、单位、统计量、引文锚点、否定词表、强度/对冲词表、条件模式、计划/完成标记、长度比、锁定段、结构。不能判断因果/外推/引文归属是否被挪给另一命题、同义改写是否等义——这些由 SKILL §5 语义六查与人工/模型复核承担。
- 词表存在误报漏报（已在否定词表排除“无人机/无机/无线”等常见非否定词，但不可穷尽）。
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
| 锁定段被改 | 恢复逐字原文 | `locked_changed` |
| 预算不足/中断 | 已改保留，未改标 `pending_review`，`status=partial` | — |

## 9. 复用与扩展

- **换案例**：只换 `input.json` 与 Word；脚本按 `case_index.json` 的 targets 自适应（E01–E08、E09 或其它编号均适用），无需改代码。
- **扩词表/规则**：`fidelity_check.py` 顶部常量（`UNITS`、`ZH_HEDGE`、`COND_PATTERNS`、`PLAN_ZH` 等）与 `references/rules.md` 同步维护；新增规则应同时补 `selftest.py` 负例。
- **评委/同事复现**：`python3 scripts/selftest.py` 一条命令即可（不依赖网络、不依赖外部文件）。

## 10. 版本与来源

| 版本 | 日期 | 变更 | 平台 attempt / 分 |
|---|---|---|---|
| v1 | 2026-12-04 | 最小版：SKILL + 结构校验 `fidelity_check.py` + 示例 | 141610（xingyao，workbuddy-agent+glm-5.3-flash）= 71.3333 |
| v2 | 2026-12-20 | +docx_probe（Word 高亮/批注/编号/锁定/表格/哈希）+保真机检 8 类规则+references/rules.md+渲染合成样例 selftest（29 项）+SUBMISSION.md+RUN_RECORD.md；SKILL 122 行 | 待提交 |

- 本包内容全部为原创文本与标准库代码；`examples/` 与 `RUN_RECORD.md` 中的样例均为自建合成数据（虚构）。
- 公开题面：科研写作｜保真改写：AI 特征如何改得更好（challenge `ai-e194e609`）。
