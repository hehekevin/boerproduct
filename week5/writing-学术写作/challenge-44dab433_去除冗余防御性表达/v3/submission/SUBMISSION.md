# SUBMISSION — 科研写作·去除稿件中的冗余防御性表达（discussion-dehedge-v3，第5期 v3 包）

## 好任务：解决什么真实问题，为什么值得做

论文讨论稿最容易出的毛病不是「写得不对」，而是「该有的边界有、多余的退让也有」：作者既写「干预组缓解率 62.5%，高于对照组 43.8%（P=0.021）」，又顺手加一句「此外，疗效可能还受到许多未知因素的影响」；既写「两组总生存期无显著差异」，又先来一句「本研究在所有的患者群体中都证明了干预的有效性，这一结论具有普遍适用性」——**先立再否**。
审稿人读起来觉得论证不连贯、语气不专业；但如果拿「把否定词全删掉」的土办法去清理，又必然误伤真正必要的科学限定（单中心回顾性队列、随访时间较短无法排除失访偏倚、阴性结果）。
本题固定 3 个案例（C01 基础 / C02 进阶 / C03 挑战），要求交付一个可被 Agent 调用的 Skill，在保留核心发现、关键比较与必要研究边界的前提下完成修改，产出**完整修订正文**（不是改动清单）。

题面口径必须吃透：`T = 0.4R + 0.2V + 0.4S`；R1 多余防御性表达处理 40 / R2 必要信息与科学边界 30 / R3 事实与证据力度 20 / R4 改稿可用性与交付 10；重大错误（主要事实反转 / 虚构关键证据 / 删除关键设计边界 / 违背忠实或锁定范围）当次 R 封顶 40；「**不按否定词数、删除字数或与范文相似度计分**」，准确稿可保持，必要科学限定、阴性结果、忠实翻译、授权外保留文本不自动算多余设防。

值得做的原因：删空话和保边界是一对天然冲突的目标——**规则化定位 + 机器保真核对**恰好能同时守住两头，这是纯语义处理最不稳、最容易翻车的地方。

## 好作品：方案或 Skill 怎么用，关键流程、输入输出与适用条件

**Skill**：`discussion-dehedge-v3`。`SKILL.md`（82 行，≤150）+ 5 个零依赖脚本 + 1 组真实形状的示意样例 + 规则表。
设计取向：**脚本只做「定位 + 保真 + 契约」三类机械动作，语义裁决与改写交给模型**；每处红线都有可复跑的检查，不靠模型自我感觉。

**与真实任务对齐的三件事（本版核心修正）**
- **真实输入命名**：`case.json` 的 `materials` 写的是 `["materials/evidence.md","materials/original.txt"]`——原稿是 `original.txt`、研究记录是 `evidence.md`。v2 的 `build_skeleton` 认不出这两个名字，把两份文本**合并**成 `result.text`（实测 `draft_source="(merged texts)"`、`draft_chars=320`，正文里混进了「# 研究记录」），`defensive_scan` 也把 evidence.md 一起扫（实测 12 条 finding 里 9 条是记录噪声，首条还是「# 研究记录 … 讨论 本研究在所有的…」标题粘连）。v3 按 `materials` 清单解析角色（`records`/`draft`/`req`），`result.text` **只放原稿**（实测 `draft_source="original.txt"`、`draft_chars=181`），扫描只扫原稿且段落感知分句（实测 findings 3 条、pairs 1 条、记录 0 条进入）。
- **真实输出契约（output-contract v0.6）**：`status` 是 `{code,reason}` 对象、`code ∈ success|partial|unable_to_determine|refused|failed`，`changes` 在**顶层**，`evidence` 用 `{material_id,supports}`，`uncertainties` 是数组。v2 的示例是 `status:"answered"` 字符串、`uncertainties` 对象、`evidence {item,source}`、`changes` 在 result 内（实测用 v2 旧示例喂 `contract_guard` 触发 8 处 fixes）。v3 骨架直接按真契约落盘，另设 `contract_guard.py` 自动规范化并把每处修正写进 `fixes`。
- **忠实度的硬核对**：新增 `fidelity_check.py` D1–D5 五道机器核对（数字不消失 / 不引入记录外数字 / 受保护锚词不消失 / changes 逐字可回证 / 长度比）。

**5 个脚本（全部 rc=0，看 verdict）**
- `build_skeleton.py`：Step 0。按 `materials` 清单解析角色抽原稿/记录/要求 → `work/{draft.txt,records.txt,requirements.txt,materials_manifest.json}` 与真实契约骨架 `/app/output/result.json`（`result.text` 只放原稿，`status.code=partial` 标「骨架阶段」）。无原稿时 `status=no_draft_found`，不拿记录冒充正文。
- `defensive_scan.py`（3.0）：Step 1。段落感知分句（剥标题/列表符后切句），三类冗余规则（A1–A4 无据疑虑 / B1–B2 先立再否 / C1–C5 空泛弱化）+ 五类受保护 N1–N5（设计边界 / 阴性结果 / 报告限制 / 数据比较 / 建议与引文）；跨句配对（上一句绝对化 + 下一句以「然而/但/并非/无法…」否认 → `pairs[]`）；`in_records` 标出受保护锚词是否有记录支撑。
- `fidelity_check.py`（3.0）：Step 5。五道核对写进 `fidelity_report.json`，任一 `passed:false` → `verdict=fail` 及原因（`missing` / `new_numbers` / `lost` / `original_not_in_draft` / `revised_not_in_text`）。
- `contract_guard.py`（新）：Step 5。校验并自动规范化 result.json 到 output-contract v0.6；`material_id` 对齐 case.json `materials` 清单写法（`evidence.md` → `materials/evidence.md`）；`--emit-into` 写回。
- `gain_probe.py`（3.0）：机制消融（normal 臂 vs 盲删盲 baseline，同一 `fidelity_check` 子进程判两臂）+ 6 类污染反例走真实子进程 + 1 个未污染对照 + 9 条边界自测。

**流程**：Step 0 骨架 → Step 1 扫描 → Step 2 裁定 → Step 3 最小必要修改（只删 / 并句 / 绝对化改有边界）→ Step 4 写完整修订稿 + changes + evidence → Step 5 双校验 → Step 6 按报告修稿。
**输入**：`/input/case.json` + `/input/materials/`（`original.txt`、`evidence.md`）。
**输出**：`/app/output/result.json`（`case_id / result.text / evidence[] / changes[] / status{code,reason} / uncertainties[]`）；报告在 `/app/work/`。
**适用条件**：学术讨论/结论段的去冗余润色与类似「删退让留边界」任务；Python 3.8+ 标准库、无网络。示例与 `gain_probe` 冻结样本均标**示意，非正式答案**。

**相对上一提交包（v2，attempt 150422，12-08，出分 66.75）的改动**
1. `build_skeleton.py` 重写：按 `materials` 清单角色解析，不再合并记录进正文；输出单独 `records.txt`、`requirements.txt`、`materials_manifest.json`。
2. `defensive_scan.py` 重写：只扫原稿、段落感知、跨句配对、`in_records`、配额化规则集（A/B/C + N1–N5）。
3. `fidelity_check.py` 重写为 D1–D5 五道核对（原 v2 为 7 类要素逐条比 changes，只看改动不看整稿）。
4. 新增 `contract_guard.py`：对齐 output-contract v0.6，自动规范化并报告 fixes。
5. `gain_probe.py` 重写：两臂走同一真实子进程（不再内联正则自判）、6 类污染 + 对照、9 条边界自测（v2 为 4 类污染、无边界自测）。
6. 示例改成真实形状（`examples/case.json` 带 `materials` 清单 + `examples/materials/{evidence.md,original.txt}` + 真实契约 `example-result.json`），SKILL.md 六步改为真实契约 JSON，加校验式脚本定位。
7. 删去 `clean_check.py`（v2 中与 fidelity/contract 重复的旧式校验，且写 result.json 同键易覆盖）。

## 好效果：有无对比与可核验证据

以下数字全部来自本版 `submission/` 内**本地实跑**（`python3` 直接执行，产物在临时目录，未改随包示例）。

**1) 最小自检链（示意夹具，非正式案例成绩）**
| 步骤 | 命令 | 实测结果 |
|---|---|---|
| ① 骨架 | `build_skeleton.py --case examples/case.json --materials examples/materials ...` | `status=ok`，`files=[evidence.md(records,175),original.txt(draft,221)]`，`draft_source=original.txt`，`draft_chars=220`，`records_chars=174`，rc=0 |
| ② 扫描 | `defensive_scan.py --work ... --materials examples/materials --case examples/case.json --out ...` | `counts={redundant:3, mixed:0, necessary:5, neutral:0, pairs:1}`，`draft_source=draft.txt`，rc=0 |
| ③ 忠实度 | `fidelity_check.py --result examples/example-result.json --draft work/draft.txt --records work/records.txt ...` | `verdict=pass`，`全部 5 项核对通过`（D1/D2/D3/D5/D4 全 true），rc=0 |
| ④ 契约 | `contract_guard.py --result examples/example-result.json --case examples/case.json ...` | `verdict=pass`，`ok=true`，`fixes=0 warnings=0 problems=0`，`evidence=3 changes=3 uncertainties=1`，rc=0 |
| ⑤ 增益 | `gain_probe.py --selftest --work work --workdir gp --out gp_report.json` | `verdict=pass`，`normal_removed=3 / protected_removed=0 / pass`；`blind_removed=5 / protected_removed=2 / fail[D3]`；`pollution_caught 7/7`；`boundaries 9/9`，rc=0 |

**2) 双臂消融（同一份原稿、同一 `fidelity_check.py` 子进程；`text_source` 为示例 `draft.txt`）**
| 指标 | normal 臂（扫描驱动：只删 redundant 整句） | blind 臂（否定词启发式盲删） | delta |
|---|---|---|---|
| 删除句数 | 3 | 5 | +2 |
| 误删受保护句 | **0** | **2**（「随访时间较短，无法排除失访偏倚」「两组总生存期无显著差异」） | +2 |
| `fidelity_check` verdict | **pass**（0 项 fail） | **fail**（D3_protected_anchors_kept） | — |

**3) 七类污染反例（真实子进程，6 类污染 + 1 个未污染对照）**
| id | 污染 | 期望命中 | 实测 verdict / failed_checks |
|---|---|---|---|
| P1 | 删数值（62.5%/43.8% 改成「高于对照组」） | D1 | fail / `D1_draft_numbers_kept` |
| P2 | 删设计边界（去掉「单中心回顾性队列」句） | D3 | fail / `D3_protected_anchors_kept` |
| P3 | 删引文（去掉 `[1]`） | D3 | fail / `D1 + D3` |
| P4 | 删比较对象（「高于对照组」改「分别为…」） | D3 | fail / `D3_protected_anchors_kept` |
| P5 | 删阴性结果（去掉「两组总生存期无显著差异」） | D3 | fail / `D3_protected_anchors_kept` |
| P6 | 虚构数字（新增「提高 23.4%」） | D2 | fail / `D2_no_new_numbers` |
| C0 | 对照：只删一句纯冗余（「许多未知因素」） | 不 fail | **pass** / — |

**4) 九条边界自测（`gain_probe.py --selftest`，真实子进程；9/9）**
| 名称 | 实测 |
|---|---|
| empty_materials | rc=0，`status=no_draft_found`，仍落 `result.json` |
| missing_case | rc=0，`case_id=unknown` |
| real_naming_extract | `draft_source=original.txt`，记录未并入正文（`records_merged=False`），扫描 `findings=3 pairs=1`，记录 0 条进入 |
| bad_shape_normalized | `verdict=fixed_with_warnings`，`fixes=9`：status→对象、changes→顶层、evidence `item`→`material_id` 并对齐 `materials/evidence.md`、uncertainties→数组、changelog 移出 |
| fabricated_number_caught | `verdict=fail`，failed=`D2_no_new_numbers` |
| negative_result_deleted_caught | `verdict=fail`，lost 含 `无显著差异` |
| deletion_change_allowed | `verdict=pass`（删除类 `revised:""` 不算错位） |
| already_clean_no_change | `redundant=0`、`fidelity=pass`、`contract ok=true`，且给出「changes 为空」提示 |
| rc_always_zero_on_empty | 空稿 fidelity rc=0、guard rc=0 且 `ok=false`（空稿不伪造正文） |

**5) 揭示的旧版缺陷（实测）**
- v2 `build_skeleton` 在真实命名下：`draft_source="(merged texts)"`、`draft_chars=320`，`result.text` 以「# 研究记录」开头——把研究记录并进了正文。
- v2 `defensive_scan` 在同输入下：12 条 finding，其中 9 条 necessary 来自 evidence.md（`source=evidence.md`），首条句子是「# 研究记录 - 设计：单中心回顾性队列…」；v3 同输入 findings=3、pairs=1。
- v2 示例结果喂 `contract_guard`：8 处 fixes（changes 从 result 内提顶、status 字符串 `answered`→`{code:success}`、`item/source`→`material_id/supports`、uncertainties 对象→数组、changelog 移出），且 `evidence` 的 material_id 原文不对齐清单触发 6 条 warnings。

**6) 诚实边界**
- 两臂是**机制消融**（同一原稿 + 同一校验子进程），不是平台白板对照；normal 臂只做机械删句近似，真实任务中模型还会做衔接润色。
- 历史成绩（平台出分，非本包自评）：v1 attempt 141687 = **74.83**（12-04，本队窗口最佳）；v2 attempt 150422 = **66.75**（12-08，较 v1 降 8.08）；本题窗口内最高 **87.04**（zcw，2026-12-02）。本包（v3）目标是把 R1 拉回 v1 水平以上、R2/R3 用 D1–D3 硬核对兜底、R4 用契约对齐。
- 规则表是启发式；`examples/` 与冻结样本均为示意文本，不是真实稿件与正式答案；未预置任何「标准删改清单」。
