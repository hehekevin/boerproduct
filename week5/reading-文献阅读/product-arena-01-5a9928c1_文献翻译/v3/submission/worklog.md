# worklog

- 读取 v1/v2 提交包与平台历史：v1（attempt 141599）77.6667 分，v2（attempt 170560）扩为 7 脚本 14 项校验后 73.0 分倒退 4.67 分；复盘结论为 v2 路线过重挤压翻译预算，v3 回到 v1 单脚本成功路线做轻量增强。
- 设计决策：v3 只保留 2 个脚本（verify_alignment.py 重写为 academic-paper-translate/3.0；新增 gain_probe.py），不新增模型阶段，SKILL.md 压到 113 行（≤150）。
- 重写 scripts/verify_alignment.py：C1–C11 机械检查，逐项输出 {id,item,expected,applied,match,note}；四闸门（alignment_complete/glossary_enforced/relation_fidelity/traceable_result）四态输出；任何路径退出码恒 0，仅 --strict-exit 可选；新增 --out / --emit-into / --sync-booleans / --mode 子集 / --ablate all（关闭 C3/C4，机制消融）。
- 自测修缺陷：--mode result 原先用空 units 导致 stats 复算误报 fail，改为任何模式先解析双语文件；--ablate all 字符串按逗号切分修单位；py_compile 通过。
- 新建 examples/ 示意夹具（标「示意，非正式结果」）：example-case.json（11 键 output_contract）、bilingual.md（P1–P4/F1/E1/R1 共 7 单元，P4 含 [!UNCLEAR] 并登记 uncertainty）、glossary.csv（4 locked + 1 pending，含 variant 列）、result.json（11 契约字段 + 脚本回写 verification_auto/gain_evidence）。
- 新建 scripts/gain_probe.py：同输入 full 臂 vs --ablate all 消融臂 + 19 类污染注入（术语未强制/禁用变体/locked 缺译名/status 非法/丢数字/丢单位/丢交叉引用/丢否定/丢限定/占位符残留/标记未登记/stats 虚增/自述造假/段号重复/空译文/缺定位/case_id 不符/status 非法/缺契约字段）+ 11 项边界（空文件/缺文件/坏 JSON/未知参数/恒 0/--strict-exit/--mode 子集/空输入不抛异常），--emit-into 写 gain_evidence，恒 0 退出；修复 emit-into 默认读 examples/result.json 的路径问题与 _run 返回括号笔误。
- 实测（示意夹具）：完整臂 verdict=pass、checks 11/11、4 闸门 enforced、术语一致率 1.0（9/9）；--ablate all 后 9/11、glossary_enforced=skipped_ablation；污染 19/19 vs 15/19（漏掉的 4 类全为术语类）；边界 11/11；异常路径 rc=0。
- 新建 resources/result-template.json（11 契约字段 + verification_auto/gain_evidence 占位说明）与 resources/checklist.md（A 机械 C1–C11 / B 流程语义复核 / C 最小运行清单，逐条附实测结论）；重写 examples/README.md（示意声明 + 复现命令 + 真实案例替换方式）。
- 重写 SKILL.md（113 行）：8 条强制协议（含退出码恒 0、失败也交付、增益层降级 available=false）、契约速览、五步流程、双语格式、C1–C11 表与四态闸门、异常处置表、最小调用示例（示意）、已知限制与维护。
- 重写 README.md（文件清单 16 个文本文件 / 快速开始 / 输入输出与适用 / 本机实测数字 / v1→v3 版本对照 / 生态十项 / FAQ / 版本维护）与 SUBMISSION.md（好任务/好作品/好效果，含 v1 77.67 与 v2 73.0 的诚实对照与机制消融≠白板对照声明）。
- 更新 GITHUB_URL.txt 指向 week5/…/product-arena-01-5a9928c1_文献翻译/v3/submission（第一行链接，第二行相对路径）。
