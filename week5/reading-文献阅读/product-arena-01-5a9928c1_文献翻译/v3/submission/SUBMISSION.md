# SUBMISSION — 文献翻译（academic-paper-translate v3）

## 好任务

科研人员读英文论文，常见需求是"整篇译成中文、术语前后统一、段落能对回原文、数字单位与图表引用别翻错"。这道题考的是把这种需求做成可被 Agent 调用、可复核的 Skill：术语稳（同一术语全篇同一译名且真正执行而不只是写在提示里）、段落全（段号与原文一一对应，不漏段不重复）、关系准（否定、限定、数字单位、公式与文献编号与原文一致）、可核验（每段指回原文并说明译法依据，译不准处明确标注）。值得做的原因：基础 Agent 做长文翻译最常见的失败恰是术语漂移、跨页漏段、限定词丢失与"看起来通顺但数字单位错了"，这些都能被机械检查抓住。

## 好作品

- **入口**：`SKILL.md`（113 行）定义 8 条强制协议与五步流程——S1 输入识别并先落 result.json 骨架 → S2 文本获取（PDF 文字层/OCR 分支）→ S3 分段编号 + 术语表锁定（locked/pending）→ S4 分批翻译（3–6 段/批，注入 locked 术语子集、上段上下文、`⟪…⟫` 占位符保护）→ S5 装配、脚本核验并回写。
- **核验器**：`scripts/verify_alignment.py`（`academic-paper-translate/3.0`，纯标准库）做 C1–C11 机械检查：C1 段号连续唯一 / C2 单元结构 / C3 locked 术语强制与禁用变体 / C4 术语表自洽 / C5 数字 / C6 单位 / C7 交叉引用标签 / C8 否定与限定 / C9 占位符残留 / C10 标记登记 / C11 result 契约、stats 复算与 verification 自述诚实性；分 4 个闸门（alignment_complete / glossary_enforced / relation_fidelity / traceable_result），四态输出（enforced/failed/partial/skipped_ablation）；任何路径退出码恒 0，`--emit-into` 把结构化报告写回 result.json 的 `verification_auto`。
- **增益自检**：`scripts/gain_probe.py` 用同一校验器对完整臂与 `--ablate all` 消融臂各跑一遍，叠加 19 类污染注入与 11 项边界（空文件/缺文件/坏 JSON/未知参数/`--strict-exit`/`--mode` 子集），`--emit-into` 写 `gain_evidence`。
- **资源**：`examples/` 5 个示意文件（均标「示意，非正式结果」）、`resources/result-template.json`、`resources/checklist.md`（机械/语义/最小运行三层）、`terminology-template.csv`、`segment-map-template.csv`。
- **适用条件**：英文为主的科研论文全文或指定区间；零第三方依赖；按 ≤20 次模型请求设计，核验与自检 0 模型请求。

## 好效果

- **平台历史（诚实对照）**：v1（attempt 141599）平台得分 **77.6667**；v2（attempt 170560）扩为 7 脚本 14 项校验的重管线后得分 **73.0**，倒退 4.67 分，复盘判定为路线过重挤压翻译预算。v3 因此**回到 v1 单脚本成功路线做轻量增强**：不新增模型阶段、仅 2 个脚本，把核验结果结构化、退出码恒 0、补增益自检与文档。
- **本地实测（示意夹具，可复现）**：完整臂 `verdict=pass`、`checks 11/11`、4 闸门 `enforced`、术语一致率 1.0（9/9，locked 4 条）；`--ablate all` 后 `checks 9/11`、`glossary_enforced=skipped_ablation`；污染注入 **19/19（完整臂）对 15/19（消融臂）**，被消融臂漏掉的 4 类恰为术语类缺陷（术语未强制、禁用变体、locked 缺译名、status 非法）；边界 **11/11**，全部异常路径 `rc=0`。
- **诚实边界**：以上增益证据是**同输入机制消融**（同一校验器两臂对照），证明"关掉术语强制闸门后会少拦一类缺陷"，**不是**平台基础 Agent 与 Skill Agent 的白板对照；后者由评测方生成。包内无可执行脚本的"完整翻译"演示，也不预置正式答案。
