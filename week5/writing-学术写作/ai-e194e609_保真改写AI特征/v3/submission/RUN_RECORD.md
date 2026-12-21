# RUN_RECORD.md — M02 运行记录（公开材料运行记录）

本文件记录一次**完整、可复现的实际运行**：输入、配置、过程、输出、证据、缺失与状态，用于核验本 Skill 的加载、执行与产物形态。

## 1. 运行标识与环境

| 项 | 值 |
|---|---|
| 运行编号 | RUN-2026-12-21-X01（v3） |
| 时间 | 2026-12-21（北京时间 12:40 前后） |
| 环境 | Windows 11，`python3`（3.13.12，仅标准库；无第三方包、无联网） |
| 执行脚本 | `scripts/docx_probe.py`（v3.0）、`scripts/fidelity_check.py`（v3.0）、`scripts/selftest.py`（v3） |
| 执行模型（提交配置） | `glm-5.3-flash`（harness：`workbuddy-agent`，平台 CLI 记录）；模型改写步骤的输入/输出见 §3.2 的合成样例 |
| 随机设置 | 本记录只运行**确定性脚本**（无模型调用、无采样）；模型侧的 temperature/top_p/seed 由评测 harness 配置，本 Skill 不设也不假设固定 seed；脚本层无随机组件（`selftest.py` 仅临时目录名随机，不影响断言） |
| 工作目录 | 临时目录 `cases/X01/`（输入）、`work/`（中间产物）、`result.json`（骨架与定稿） |

## 2. 输入（如实说明：官方 P01 的 .docx 不在可下载公开数据内）

- 公开数据集 `paper2arm-task-ai-e194e609-34be03f4@1` 的 `public-manifest.json` 只列出并打包了 5 个文件：`common/task-instruction.txt`、`common/output-requirements.md`、`cases/C01/input.json`、`cases/C02/input.json`、`cases/C03/input.json`。三份 `input.json` 只给出 Word 的文件名与 SHA-256（C01 `5578e0ba…`、C02 `d6a6771d…`、C03 `ec4be349…`），**未随包提供任何 .docx**；题面提到的 P01 公开开发案例（`P01_公开开发案例.docx`，SHA-256 `a82d8c8c…`）同样不在可下载数据内。
- 因此本次运行使用**自建合成样例 X01**（虚构内容，非任何固定案例），结构与题面描述一致：Word 正文 + 8 个编号且黄色高亮的编辑目标 E01–E08 + 1 条原生批注（对 E06 的锁定要求）+ 1 张表 + 1 段作者编辑要求 + 未编号只读段 + 中英混合 + `p < 0.05`、`95% CI`、作者–年引文与 `et al.` 引文；另用**自建合成样例 P02**（湿地碳储量，5 段，无锁定批注）演示多案例根目录选案与 index 定位。
- 合成 `.docx` 由 `scripts/selftest.py` 在运行时临时生成（包内不携带二进制，遵守“提交包只收文本类文件”）。
- 输入 `input.json`（与 `examples/example-case.json` 同）：

```json
{"case_id":"X01","material":{"filename":"X01_demo.docx","path":"materials/X01_demo.docx","format":"docx"},
 "output_contract":["case_id","result","evidence","status","uncertainties"],
 "instruction":"合成示意：读取 Word 正文、表格及原生批注；仅改编号段；逐段交付替换稿（可粘贴、无编号前缀）与保真核对表。"}
```

## 3. 过程与输出

### 3.1 生成样例并探测（Step 0，v3 新增 `--case-id`）

```bash
python3 scripts/selftest.py          # 运行时用 zipfile 在临时目录合成 X01_demo.docx、P02_demo.docx
python3 scripts/docx_probe.py --case cases/X01/input.json --case-id X01 --out-dir work --emit-skeleton result.json
```

真实输出（stdout 摘要）：

```
{"ok": true, "case_id": "X01", "docx": "X01_demo.docx", "sha256_match": null,
 "stats": {"paragraphs": 11, "tables": 1, "targets": 8, "comments": 1,
           "author_notes": 1, "locked_paragraphs": 1},
 "target_ids": ["E01","E02","E03","E04","E05","E06","E07","E08"],
 "index_path": "work/case_index.json", "skeleton_path": "result.json", "notes": [],
 "ambiguous": false, "case_candidates": 1}
```

- `case_index.json` 中：`case_path` 指向被选中的 `input.json`，`case_id_requested="X01"`，`ambiguous=false`，`case_candidates` 列候选；8 段目标均 `has_yellow=true` 且有 `yellow_spans`；E06 关联批注「锁定要求：本段逐字保留，不得修改。」→ `locked_hint=true`；`author_notes` 命中「编辑要求：仅改写编号段落，其余段落不改」；`tables` 抽出 2×2 表；`docx_sha256` 为实测值。
- `result.json` 骨架：`case_id=X01`、`status=partial`，8 条 `rewrites` 的 `original` 已由脚本填入、`rewrite` 为空，8 条 `fidelity_checklist`、8 条 `evidence` 已建位；`changelog[0].note` 记下 `case_path=X01/input.json, docx_sha256=<前16位>, sha256_match=null`（运行时输入 sha256 回写位）。

### 3.2 逐段改写（Step 2–3，合成样例的示范输出）

- E01 删空泛评价“具有重要意义”，保留“拟采用…预计在 2026 年完成 3 个样地”的方案状态与数字；
- E02 删冗余“已有”，保留引文「（张伟等，2023）」、条件「在湿度高于 80% 时」、范围「仅在 2 个样地中」与强度词「显著」；
- E03 删元话语“值得注意的是”，保留对冲「可能」；
- E04 删冗余“已”，保留全部数字 `12 / 6 / 84.3% / p < 0.05 / 95% / 78.1% / 89.2%`；
- E05（英文）压缩被动句，保留 `(Smith et al., 2022)`、`may`、`not`；
- E06 为锁定段：原样保留，`change_note` 写明“锁定段原样保留。”；
- E07 只去冗余“了”，保留「证明」「所有」的强度与范围；
- E08 删“综上所述…前景广阔”空泛表态，改为可核查的下一步（不添数字）。
- 每条 `rewrite` 均为**可粘贴正文、不带 `【E0X】` 编号前缀**（v3 起）；完整 JSON 见 `examples/example-result.json`（`_notice` 标注：合成示意输出，非正式答案）。

### 3.3 机检定稿（Step 4，v3 起可省略 `--case`）

```bash
python3 scripts/fidelity_check.py --result result.json --index work/case_index.json --emit-into --out work/fidelity_check.json
```

真实输出：

```
[check] verdict=pass targets=8 pass=8 review=0 fail=0 structure=0
```

回写 `validator`：`{"tool":"faithful-rewrite/fidelity_check","version":"3.0","verdict":"pass","counts":{"targets":8,"pass":8,"review":0,"fail":0},"fail_codes":[],"review_codes":[]}`。
report 中 `notes` 记录 `E06 kept_as_is`；“原样返回但未说明理由”的检查在 E06 有 `change_note` 时通过。

### 3.4 自检与负例/异常/选案（同一套脚本）

```bash
python3 scripts/selftest.py
```

真实输出摘要：

```
[PASS] P0 probe rc=0 / P1 probe 找到 E01-E08 / P2 黄色高亮 spans 命中 8 段
[PASS] P3 批注关联 + 锁定提示(E06) / P4 表格+作者要求段落识别 / P5 骨架落盘
[PASS] N0 正例 verdict=pass 8/8
[PASS] N01 number_dropped … N18 unit_dropped（18 项负例，各自命中预期代码）
[PASS] PX1_prefix_bracket verdict=review code=id_prefix_in_rewrite
[PASS] PX2_prefix_plain  verdict=review code=id_prefix_in_rewrite
[PASS] S1 多案例根目录不静默：ambiguous=True notes=['发现 2 个候选案例（P02=P02, X01=X01）；暂取 …']
[PASS] S2 --case-id P02 选中 P02（5 段） case_id=P02 docx=P02_demo.docx ids=['E01','E02','E03','E04','E05']
[PASS] S3 cwd 位于 P02 时 --auto 推断 P02 case_id=P02
[PASS] S4 --case-id C09 无匹配：rc=0 且 notes 明示 ['--case-id C09 未匹配任何候选（候选：P02, X01），回退首个候选 …']
[PASS] S5 仅凭 index 定位 P02 案例：pass 5/5 verdict=pass case_path=…/P02/input.json
[PASS] E1 result 不存在：rc=0 且 verdict=fail / E2 probe 找不到 case：rc=0
[PASS] E3 --emit-into 回写 validator / E4 参数错误：rc=0
SUMMARY: 36 PASS / 0 FAIL
SELFTEST_RESULT: PASS
```

## 4. 证据（可回查）

| 证据 | 位置 |
|---|---|
| 探测输出（统计、目标、高亮、批注、锁定、表格、`ambiguous/case_candidates`） | `examples/example-index.json` |
| 示范改写（无编号前缀）+ 核对表 + validator 3.0 | `examples/example-result.json` |
| 样例输入契约 | `examples/example-case.json` |
| 自检代码（生成两个样例、正/负/前缀/选案/异常项） | `scripts/selftest.py` |
| 机检代码与规则表 | `scripts/fidelity_check.py`、`references/rules.md` |
| 默认配置（语言/锁定/作者要求优先级） | `config.json` |
| 另一份异构真实样式 `.docx` 的探测 | `docx_probe.py` 正常退出，抽出 `paragraphs=5, targets=3`（E01–E03，其中 1 段黄色高亮），无异常 |

## 5. 缺失与限制（如实记录）

1. **官方固定案例 C01–C03 与公开开发案例 P01 的 .docx 未提供**：公开数据集只含 3 个 `input.json` 与 2 个公共说明；本记录不包含任何 C01–C03/P01 的改写结果，也不声称作过这些案例的运行。
2. **无模型调用的确定性运行**：§3.1–3.3 为脚本层运行；改写文本为合成样例的示范值，不代表执行模型的真实输出质量。
3. **未做真实 A/B 配对**：没有 A 组（无 Skill）运行记录，不填写任何 V 分或平台分。
4. **哈希校验路径**：`X01_demo.docx` 的 `input.json` 未声明 sha256（`sha256_match=null`）；不一致分支已在 v2 的 `--auto` 测试中实测（`sha256_match=false` 并给出 notes），v3 保持该逻辑不变。
5. **开发机特异路径**：v3 在 Windows 开发机上验证时，`/app` 会解析为 `D:\app` 并被自动发现逻辑扫描；Harbor 沙箱内 `/app` 为工作目录，S3 的 cwd 推断已用 P02 临时目录单独验证（`S3 PASS`）。

## 6. 状态

| 字段 | 值 |
|---|---|
| status | `answered`（合成样例 8/8 段完成改写、核对表齐全、机检 `pass`） |
| pending_review | 空 |
| missing | 官方 Word 材料不在可下载数据内（见 §5.1） |
| 异常 | 无未处理异常；E1–E4 降级路径均返回码 0 并给出可读结论 |
| 复现 | 在 `submission/` 目录执行 `python3 scripts/selftest.py`，应得 `SUMMARY: 36 PASS / 0 FAIL` |
