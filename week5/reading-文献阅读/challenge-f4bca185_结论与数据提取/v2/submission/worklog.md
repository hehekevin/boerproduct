# worklog — clean2table-r4（challenge-f4bca185，第5期 v2 包）

- 重读第5期题面 task.md 与 v1 提交包（r3，attempt 141377，72.0 分）：确认四问验收（规得齐/换得准/合得对/追得回）与六类评分维度未变，本版走「机械校验 + 恒0退出 + 增益对照」增强路线，不改换算/归一/去重语义。
- 审计 v1 `clean_run.py` 退出码：`do_check` 内容 FAIL `return 1`、`do_run` 失败分支 `return 1`、`main` 异常 `return 2`、argparse 错误 exit 2 —— 违反退出码恒 0 铁律，列为首个修复项。
- 改造 `clean_run.py` 至 r4：`main` 捕获 `SystemExit`、`parse_known_args` 容错，任何路径退出 0（仅 `check --strict-exit` 可选返回 1）；`do_run` 失败分支补 `cleaned_table/changelog/pending_review/summary` 与 DEFAULT_CONTRACT 键，`status=input_error/partial` 仍交付。
- 新增机械校验器 C1–C14：每项输出 `{id,item,expected,applied,match,note}`；`--out` 写报告 JSON、`--emit-into` 写回 `result.json.verification`（verdict/gates/checks/problems/counts）；五道闸门四态（enforced/failed/partial/skipped_ablation）。
- C7 升级为真复算：标量 `round(value_in*net_factor 或 rule_factor+offset, precision)==value_final==new`，区间 `ends` 双端各自复算（v1 只查 trace 字段存在）；C14 新增 ledger 与 changelog 逐字段同号同值比对；C10/C11 补齐 pending→human_review 闭环与四类脏值 pending 同号登记；C13 新增 claims source_id/location 指针回溯。
- 实现 `--ablate all` 机制消融：关闭 C7/C10/C11/C13/C14，其余检查保持应用，供增益对照双臂比较。
- 新增 `scripts/gain_probe.py`：交付消融（同输入 full vs `--ablate all`）+ 17 类污染注入（每类对应一条检查）+ 7 项边界自检（基线/确定性/空对象/非对象/缺文件/空表/坏 JSON），`--emit-into` 写回 `gain_evidence`。
- 修正 `do_profile` 单位令牌统计：只统计可解析出数值的单位（避免把 "25C pH7" 之类文本误报为单位）。
- 重做示意夹具：`examples/example-case.json` 扩为 6 行（覆盖字段映射/同义归一/标量+区间换算/重复合并/科学冲突/未知单位脏值/缺失记号七类），新增 `examples/example-rules.json`（模板实例化 + FM04），实际运行生成 `examples/example-result.json`（合并/冲突/区间/缺失全部真实发生，修正 v1 示例与 README 描述不一致）。
- 本地实跑：skeleton/profile/run/check 全部 exit 0；run `rows_in=6 rows_out=5 changed=15 merged=1 pending=2 dirty=1`；check `verdict=pass` C1–C14 14/14、五闸门全 enforced。
- 双臂对照：full `checks_applied=14` vs `--ablate all` 9；`gain_probe --selftest` 污染 full 17/17 vs 消融 10/17、边界 7/7；交付消融 `gates_enforced 5 vs 1`（Δ4）。
- 退出码专项复验：坏结果默认 exit 0（verdict=fail）、`--strict-exit` exit 1、缺参数/未知子命令 exit 0；空表 case 与坏 JSON case 子进程端到端 exit 0 且写出 result.json。
- 重写 `SKILL.md`（187→130 行）：8 条强制协议（含退出码恒 0、失败交付、增益层降级）、五步流程、输出 schema、C1–C14 表、异常处置表、限制维护。
- 补齐文档：`SUBMISSION.md`（好任务/好作品/好效果 + v1→v2 + 实测与诚实边界）、`resources/result-template.json`、`resources/checklist.md`、`examples/README.md`、重写 `README.md`（实测数字/v1→v2 对照/生态十项/FAQ/版本维护）。
- 同步 `resources/rules-template.json` 与 `resources/units-table.md` 版本号至 r4 并在单位表注明 C7 机械复算（含 rule_factor）。
- 更新 `GITHUB_URL.txt` 指向第5期 v2 submission 目录；准备 pre_submit_check、gen-trace、trace validate、归档 push 与单次提交。
