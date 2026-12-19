# academic-paper-translate v3（文献翻译 Skill）

面向科研论文的**术语表强制 + 段落级双语对照 + 机器可核验**翻译 Skill。纯文本提交包，零第三方依赖，沙箱只需 `python3`（标准库）。

## 1. 文件清单（16 个文本文件，约 0.1 MB）

| 路径 | 内容 |
|---|---|
| `SKILL.md` | Skill 本体（113 行）：8 条强制协议、五步流程、双语格式、C1–C11 核验表、异常处置、限制与维护 |
| `scripts/verify_alignment.py` | 译文机械核验器 `academic-paper-translate/3.0`：C1–C11 + 四闸门 + `--emit-into` / `--sync-booleans` / `--mode` / `--ablate all`，退出码恒 0 |
| `scripts/gain_probe.py` | 增益自检：同输入 full 臂 vs `--ablate all` 消融臂 + 19 类污染注入 + 11 项边界，`--emit-into` 写 `gain_evidence` |
| `examples/` | 示意夹具（标「示意，非正式结果」）：`example-case.json`、`bilingual.md`、`glossary.csv`、`result.json`、`README.md` |
| `resources/result-template.json` | result.json 骨架模板（11 契约字段 + `verification_auto`/`gain_evidence` 占位说明） |
| `resources/checklist.md` | 三层核验清单：A 机械 C1–C11 / B 流程语义复核 / C 最小运行清单 |
| `resources/terminology-template.csv` | 术语表模板：`term_en,term_zh,variant,category,first_location,status,note` |
| `resources/segment-map-template.csv` | 分段映射模板：`unit_id,kind,location,src_text` |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果说明（含 v1→v3 诚实对照） |
| `worklog.md` | 开发与迭代轨迹 |
| `README.md` | 本文件 |
| `GITHUB_URL.txt` | 本包公开链接（第一行 GitHub 链接，第二行相对路径） |

## 2. 快速开始

```bash
# 1) 按 SKILL.md 流程产出 bilingual.md / glossary.csv / result.json（/app/output）
# 2) 机器核验并回写 verification_auto
python3 scripts/verify_alignment.py --bilingual /app/output/bilingual.md \
  --glossary /app/work/glossary.csv --result /app/output/result.json --emit-into
# 3) 增益自检并回写 gain_evidence（预算不足可跳过，写 available=false）
python3 scripts/gain_probe.py --bilingual /app/output/bilingual.md \
  --glossary /app/work/glossary.csv --result /app/output/result.json --emit-into
```

最小示意（包内夹具，非正式案例结果）：

```bash
python3 scripts/verify_alignment.py --bilingual examples/bilingual.md \
  --glossary examples/glossary.csv --result examples/result.json \
  --case examples/example-case.json --json
python3 scripts/gain_probe.py --json
```

## 3. 输入输出与适用条件

- **输入**：`/input/case.json`（`case_id`、材料、`output_contract`）、`task.md`、论文 PDF 或 UTF-8 文本。
- **输出**：`bilingual.md`（`### id | location | kind` + `SRC:`/`TGT:`/`NOTE:`）、`glossary.csv`（locked/pending）、`result.json`（11 契约字段）、`verification.md`。
- **适用**：以英文为主的科研论文全文或指定段落区间；中英混杂亦可（只译目标语言部分并注明）。不适用于纯扫描无 OCR 通道、或需要重排版的出版级排版任务。
- **预算适配**：64 次模型请求 / 900 秒 / 单响应 16384 tokens；流程按 ≤20 次请求设计，核验全部走脚本（0 模型请求）。

## 4. 本机实测数字（示意夹具，Python 3.13，可复现）

| 项目 | 实测 |
|---|---|
| 夹具规模 | 7 个单元（P1–P4 / F1 / E1 / R1），4 条 locked 术语 + 1 条 pending |
| 完整臂核验 | `verdict=pass`，`checks 11/11`，4 闸门全部 `enforced`，术语一致率 `1.0`（9/9） |
| 消融臂（`--ablate all`） | `checks 9/11`（C3/C4 关闭），`glossary_enforced=skipped_ablation`，其余 3 闸门 `enforced` |
| 污染注入自检 | 19 类缺陷：完整臂命中 **19/19**；消融臂命中 **15/19**（漏掉的 4 类全是术语类：术语未强制、禁用变体、locked 缺译名、status 非法） |
| 边界自检 | **11/11**：空双语文件 / 缺双语文件 / 缺术语表 / 坏 result.json / 未知参数 / 默认恒 0 / `--strict-exit` 仅 fail 时返回 1 / `--mode glossary` 子集 等 |
| 交付臂差值 | `checks_applied` 11 → 9（-2），`gates_skipped=[glossary_enforced]` |
| 退出码 | 所有异常路径实测 `rc=0` |

## 5. 版本对照（v1 → v2 → v3）

| 版本 | 平台 attempt | 平台得分 | 关键事实 |
|---|---|---|---|
| v1 | 141599 | **77.6667**（2026-12-04） | 单脚本 `verify_alignment.py` 轻量路线：段落对齐 / 术语一致 / 数字单位 / 占位符 / result 字段；短板：退出码 0/1 不恒 0、无逐项记录、无闸门、无增益自检、无 SUBMISSION/示例 |
| v2 | 170560 | **73.0**（2026-12-19） | 扩到 7 个脚本、14 项校验的"重管线"，实测倒退 4.67 分；复盘判定为路线过重、运行开销挤压翻译预算，回退 |
| v3（本包） | 待评测 | — | **回到 v1 单脚本成功路线做轻量增强**：1 个核验器重写为 C1–C11 + 四态闸门 + 逐项 `{id,item,expected,applied,match,note}` + 恒 0 退出 + `--emit-into`；新增轻量 `gain_probe.py`（仅 2 脚本）；补示意示例、result 模板、三层清单、SUBMISSION |

v3 相对 v1 的增量（不新增模型阶段、不改变七阶段翻译流程）：
1. 核验结果从"人读文本"升级为结构化 `verification_auto`（逐项 applied/match/note + 四闸门 + counts/stats），可直接回写 result.json。
2. 退出码恒 0、失败也输出完整报告；`--sync-booleans` 可按实测回填 verification 布尔。
3. 新增 `gain_probe.py`：同一校验器对完整臂与 `--ablate all` 臂各跑一遍 + 19 类污染 + 11 项边界，产出可复核的 `gain_evidence`（含诚实声明：机制消融≠平台白板对照）。
4. 文档补齐测试、模板、清单、示例（全部标「示意，非正式结果」）。

## 6. 生态十项

| 项 | 说明 |
|---|---|
| 依赖 | 仅 Python 3 标准库（argparse/csv/json/os/re/shutil/subprocess/tempfile 等），无 pip 包、无网络 |
| 安装 | 解压即用；在提交包根目录执行命令，无需 `chmod`（用 `python3 scripts/…` 调用） |
| 输入 | `/input/case.json` + `task.md` + PDF/文本；示例输入见 `examples/example-case.json` |
| 输出 | `bilingual.md`、`glossary.csv`、`result.json`、`verification.md`（接口见 SKILL.md §0/§2） |
| 目标用户 | 需要把英文科研论文译成中文双语对照的科研人员、编辑、Agent 工作流 |
| 验收 | `verify_alignment.py` `verdict=pass`（11/11）；`gain_probe.py` `verdict=pass`；人工复核清单清零或已登记 |
| 限制 | 术语按英文子串匹配（词形变化可能漏配）；否定/限定为启发式词表；公式只比符号编号不解析语义 |
| 失败处理 | 任何脚本路径退出码恒 0；材料缺失/失败仍写 result.json；预算不足跳过增益自检并写 `available=false` |
| 复用 | `glossary.csv` 可跨论文复用；`segment-map-template.csv` 可复用于新学科；核验器可用于任何同格式双语稿 |
| 版本 | `academic-paper-translate/3.0`（见 `verify_alignment.py` 头部 `VALIDATOR`）；变更记入 `worklog.md` |

## 7. FAQ

- **为什么 `verdict=fail` 但退出码是 0？** 设计如此：在沙箱里非零退出会被判为运行失败；结论看 JSON 的 `verdict`/`problems`，需要非零码时加 `--strict-exit`。
- **术语表能不能中途改？** 锁定（locked）后只注入不改译；无把握的术语先标 pending，首次出现括号保留英文并登记 `uncertainty`，不得为过检把 locked 改成 pending。
- **`--ablate all` 是什么？** 机制消融开关，只关闭 C3/C4（术语表强制闸门），用于证明该机制真的在拦截缺陷；平时不要加。
- **`verification_auto` / `gain_evidence` 能手写吗？** 不能，由脚本 `--emit-into` 回写；手写会被视为虚报。
- **英文数字写法不同（如 3.2% vs 3.2 %）？** 数字比对忽略千分位逗号；单位比对按符号边界匹配，建议译文保留原符号。
- **示例能直接当正式答案吗？** 不能，`examples/` 全部为示意片段，平台正式案例由评测方提供。

## 8. 版本维护

- 改术语表列名：同步 `load_glossary`、`resources/terminology-template.csv`、`checklist.md`。
- 新增检查项：在 `verify_alignment.py` 的 `run_checks` 登记 `rec(...)` 并加入 `GATES`（或 `ABLATABLE`），同时在 `gain_probe.py` 的 `POLLUTIONS` 增加对应污染样例与 SKILL.md §3 表格。
- 每次修改跑一遍 §2 最小示意命令与 `gain_probe.py --json`，确认 11/11、19/19 vs 15/19、11/11 不退化，并在 `worklog.md` 追加 `- ` 条目。
