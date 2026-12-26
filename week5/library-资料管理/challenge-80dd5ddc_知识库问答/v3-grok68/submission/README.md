# kb-grounded-qa — 科研知识库问答（整理文件，也保留版本关系）

> 基线：grok 第 4 期包 `boerai/week4/Research Library/challenge-80dd5ddc/v2`（平台 attempt 103883 / 105078，官方评分 68.0）。
> 本版（v3-grok68）只做两处小增量：命令解释器兼容（`python3`/`python` 自动选择）并补第 1 步两条命令；补文档与修正 GITHUB_URL。引擎功能代码（`hk/`、`rlkit/`）零改动。

## 1. 这是什么

一个可被 Agent 调用的科研资料库 Skill：先把真实文件库建成带定位（文件 + 版本 sha256 + 段落/块）的块索引，再让 Agent 按块作答并给出引用；每条引用由 `kb validate` 机械核验（引用文本必须真实出现在所定位的块中），没有依据的问题按 `no_evidence` / `weak_evidence` / `conflicting_evidence` 分级，而不是硬答。

对应题面的"三件事"：
1. 每个关键论断落到具体文件、版本和段落——引用坐标 = 文件 rel + sha256 + locator + 逐字 quote，`kb validate` 逐条 verified；
2. 对库里确实没有依据的问题敢说"没有"并说明缺什么——`grade:no_evidence`，unsupported 论断不计入结论；
3. 换一个人能按记录重走一遍——全部中间产物 JSON 落盘，命令固定可复跑，覆盖率（supported/claims）明示。

## 2. 目录结构

```
SKILL.md            入口：使用条件、工作流、判据对齐、异常处理
run.py              统一入口：probe / extract / emit / <模块子命令>
hk/                 输入探测与素材抽取（probe、extract、result、compliance）
rlkit/              确定性引擎（12 个模块：identity、normalize、metarepair、tags、versions、
                    filelib、sqlite_ops、ledger、soffice_ops、htmlsnap、kb 等）
selftest.py         合成数据自检（12 项：11 个模块 demo + 1 次端到端）
examples/README.md  最小示例说明（合成数据，非正式案例结果）
SUBMISSION.md       好任务 / 好作品 / 好效果
worklog.md          本版改动与实测记录
GITHUB_URL.txt      公开作品链接
```

## 3. 依赖与安装

- 只用 Python 3 标准库（实测 Python 3.13）；无第三方依赖、无安装步骤、无网络访问。
- 命令解释器自动选择：`PY="$(command -v python3 || command -v python)"`（沙箱通常有 `python3` 而无 `python`）。
- `rlkit.soffice_ops` 是可选增强：找不到 `soffice` 时诚实返回 `environment: unavailable`，不影响其余步骤。

## 4. 输入输出

| 项 | 说明 |
|---|---|
| 输入 | `/input/case.json`（结构不固定，先用 `probe` 读真实键）、`/input/task.md`、`/input/**` 材料文件；以实际文件为准 |
| 工作区 | `/app/work`（中间产物：`inputs.json`、`materials_full.json`、`inventory.json`、`versions.json`、`kb_index.json`、`claims.json`、`answer_audit.json`、`qa_report.md`） |
| 产物 | `/app/output/result.json`（`case_id` + 全部 `output_contract` 字段 + `status` + `sources` + `uncertainty` + `changes` + `artifacts`）与 `qa_report.md` |

## 5. 目标用户

需要"带来源引用、可回链、可复核"问答的科研人员、资料管理员与研究者 Agent；也适用于评审/复现类任务中对引用真实性的机械核查。

## 6. 最小自检清单（本地实测，2026-12-26）

```bash
cd submission
python3 selftest.py                    # 12/12 PASS（11 模块 demo + e2e）
PY="$(command -v python3 || command -v python)"
export SKILL="$PWD" WORK=/tmp/kbqa-work OUT=/tmp/kbqa-out
"$PY" "$SKILL/run.py" probe --case <合成case.json> --input <合成输入目录> --out "$WORK"
"$PY" "$SKILL/run.py" extract --work "$WORK"
"$PY" "$SKILL/run.py" filelib inventory <合成输入目录> "$WORK/inventory.json"
"$PY" "$SKILL/run.py" versions "$WORK/inventory.json" "$WORK/versions.json"
"$PY" "$SKILL/run.py" kb index "$WORK/materials_full.json" "$WORK/kb_index.json"
"$PY" "$SKILL/run.py" kb search "$WORK/kb_index.json" "protein function accuracy"
"$PY" "$SKILL/run.py" kb validate "$WORK/kb_index.json" "$WORK/claims.json" "$WORK/answer_audit.json"
"$PY" "$SKILL/run.py" emit --work "$WORK" --out "$OUT" --status partial \
    --artifact report="$WORK/qa_report.md" --artifact data="$WORK/answer_audit.json"
```

实测（合成 5 文件输入：1 个重复副本 + 1 对版本文件）：`probe` 识别 5 文件；`extract` 5 文件；`filelib inventory` → `n_files 5 / n_skips 0 / n_duplicate_groups 1`；`versions` → `files 5 / version_chains 1 / duplicate_groups 1 / conflicts 0`；`kb index` → 8 blocks / 5 files；`kb search` 命中带分候选（top score 4.6096）；`kb validate` → 3 条 claim：`supported 2 / unsupported 1`（无依据问题 `no_evidence`），`coverage 0.667`；篡改引文反例 → `citation_invalid / weak_evidence`，`supported 0/1`；`emit` → `result.json`（status=partial，12 个顶层键）。全部命令退出码 0。

## 7. FAQ

- **Q：`python: command not found`？** 用 `PY="$(command -v python3 || command -v python)"` 后再调用 `"$PY"`，SKILL.md 工作流已如此写。
- **Q：引用写错会被发现吗？** 会。`kb validate` 要求 quote 逐字出现在所引块中，否则 `citation_invalid` 并降级该论断（见 selftest 的 kb demo 正反断言）。
- **Q：库里没有答案怎么办？** 输出 `grade:no_evidence` 并写明缺什么（`missing`），不要把猜测写成结论。
- **Q：扫描件/不可读文件？** `extract` blocks 为空 → 进 skips，并在报告声明该部分库不可用，不作为证据。

## 8. 限制

- 只做确定性簿记与机械核验；语义理解、问题拆解、候选块取舍由加载 Skill 的 Agent 完成。
- 面向文本类材料（pdf/docx/csv/xlsx/md/txt/json 等）；纯图片/无文本层扫描件不提供 OCR。
- `soffice_ops` 未装 LibreOffice 时不可用（会诚实报告）。
- 不做联网检索；不预置任何正式案例答案。

## 9. 失败处理

检索零命中 → `no_evidence` + 缺什么；引文与定位块不符 → `citation_invalid` 并降级；证据冲突 → `conflicting_evidence` 两说并陈 + 坐标；文件不可读 → skips + 报告声明；目录为空/超出范围 → `no_evidence` + `status=partial`；重复副本版本歧义 → 版本链输出、引用坐标绑定 sha256。

## 10. 复用与版本

- 复用：`rlkit` 各模块自带 `--demo` 与 CLI，可单独复用；`kb index/search/validate` 的 JSON 产物格式固定，便于二次开发与对照。
- 版本：`kb-grounded-qa v3-grok68`（2026-12-26），基于第 4 期 grok 包 v2（2026-11-24）；引擎代码未改，仅改 SKILL.md 命令与文档。
