# worklog — recall-coverage-audit v2（challenge-0467f5db 检索覆盖率与遗漏分析）

## 2026-12-19 v2 重做记录

- 重新拉取并通读最新题面（w5redo/challenge-0467f5db/task.md，107 行）：五方向（参考集构建/覆盖测量/漏检分类/补充检索/闭环复核）、四类常见失效（以结果定义分母 / 把没找到当不相关 / 归因泛泛 / 补检空转）、判定三件事（分子分母可核对、每条漏检可指认到查询/字段/来源、补检后遗漏真降且残余有解释）；运行契约：/app/submission/SKILL.md + resources、/input/case.json、/app/output/result.json 含 output_contract 全字段、64 请求/900 秒/16384 tokens。
- 评估已有结果：历史提交 v1（140561=76.0）只有 build_skeleton/coverage_measure/verify_check 三个脚本，但 README(19169B)/worklog/examples 写的是六类枚举 + coverage/miss_registry/supplementary 结构的完整链；build_skeleton 不把参考集落入 result（coverage_calc 分母为 0）；示例跑 verify_check 判 FAIL；缺 SUBMISSION.md。⇒ 定位为"文档与交付物不一致 + 分母未自动冻结 + 校验薄弱"。
- 决定 v2 策略：恢复并升级完整七脚本链（build_skeleton / coverage_calc / miss_audit / supp_check / verify_check / schema_guard / gain_probe），统一六类漏检枚举与全套键名，四处文档口径一致，补 SUBMISSION.md，示例由 v2 链实际跑出。
- 重写 build_skeleton.py：深度探测参考集/查询/检索记录（key 命名不敏感，兼容 Crossref DOI 大写/title 数组/issued.date-parts、EuropePMC id+source=MED），自动归一化 result.reference_set.items 与 result.items（ref_id/title/year/identifiers/inclusion_reason/ref_status），--freeze 落冻结态并写 work/coverage_ledger.json 与 work/records_snapshot.json。
- 加固 coverage_calc.py：优先读 records_snapshot，记录标识符兼容顶层 doi/DOI/pmid 与 identifiers 嵌套；match_one 空 DOI 不再产生空集交集误判；--snapshot 参数。
- 加固 miss_audit.py / supp_check.py：六类枚举别名规范化（synonym_not_covered→synonym_gap 等）、兼容扁平登记字段、查询清单 id 兼容多种键名。
- 重写 verify_check.py：13 项独立复算（C1–C13）+ 台账交叉核对 C4b + 五组 gates + unbacked_numbers，回写 validator_verdict/self_check/gates；另提供 analyze(res,case,ablate,...) 细粒度引擎供 gain_probe 正常 vs 退化双跑。
- 实测示例链：build_skeleton --freeze → reference=6 (included=5, K05 retracted) source=reference_set.items | queries=2 | records=4；coverage_calc → K01/K02/K03 hit、K04/K06 miss、extra_records=1、coverage_rate=0.6/miss_rate=0.4；miss_audit PASS；supp_check PASS（Q3 新命中 K04、post 0.8/0.2）；verify_check PASS（13 项 applied+OK，gates 全 true）；schema_guard PASS。
- 增益探针实测：gain_probe --emit-into --inject-pollution → 正常模式步骤 32 vs 退化 10（delta=22）；污染副本（改 coverage_rate=1.0/清空漏检登记/清空归因/补检空转/清空证据链）正常模式判 FAIL（7 条问题）、退化模式 PASS → 校验层有效。
- 重新生成 examples/example-result.json（v2 链实际输出 + _note 标注示意）与 README v2（自测表 S1–S8、验收 A1–A10、限制边界），新增 SUBMISSION.md（好任务/好作品/好效果）。
- 自查资源：7 个脚本 ≤8、文件数 ≤50、单文件 ≤500KB、总量 ≤2MB、全 UTF-8 文本；GITHUB_URL.txt 指向 week5/.../v2。
