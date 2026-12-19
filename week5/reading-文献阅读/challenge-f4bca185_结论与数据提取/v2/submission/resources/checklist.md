# 交付前自检清单（clean2table-r4）

> 机械部分由 `python3 scripts/clean_run.py check --result /app/output/result.json --case /input/case.json --emit-into`
> 逐项判定并写回 `result.json.verification`；本清单供人工/模型复核"为什么算对"。**退出码恒 0，结论看 verdict。**

## A. 机械校验 C1–C14（check 自动执行，verdict=pass 才交付）

- [ ] C1 output_contract 字段齐全（缺键即 FAIL）
- [ ] C2 case_id 存在且与输入 case.json 一致
- [ ] C3 status ∈ answered/partial/insufficient_evidence/input_error，且空表不得 answered
- [ ] C4 summary 计数与正文一致：changed_cells=changelog 条数；rows_out=cleaned_table 行数；merged_groups=pending_items=对应条数；dirty_values=unknown_units
- [ ] C5 changelog 每条含 change_id/row_id/field/original/new/rule_id/kind，change_id 唯一，kind ∈ convert/synonym_norm/missing_mark/merge
- [ ] C6 每条 convert 带 formula 与 precision
- [ ] C7 换算 trace 可复算：标量 `round(value_in*net_factor(or rule_factor)+offset,precision)==value_final==new`；区间 `ends[0..1]` 双端各自复算
- [ ] C8 每行 `__changes__` 条数 == 该行 changelog 条数；`__raw__[fld].ledger.change_id` 在 `__changes__` 内
- [ ] C9 uncertainties 含 unreported/unverifiable/conflicts/human_review/dirty_values/summary 且 summary 非空
- [ ] C10 每个 pending_id 可在 uncertainties.human_review 中定位
- [ ] C11 dirty_values 条数 == summary.dirty_values == summary.unknown_units；kind ∈ unknown_unit/unknown_unit_or_format/field_collision/suspected_duplicate 的 pending 必须逐条登记同号 dirty_values；每条含 row_id/field/value/reason/pending_id
- [ ] C12 claims 非空，每条含 claim_id/text/kind/source_id/location/evidence，kind ∈ reported/inferred，evidence 为数组
- [ ] C13 claims.source_id ∈ row_id/rule_id/change_id（"run" 仅限无改动声明）；location 为 changelog:<id>、rows:<id>、uncertainties.dirty_values[<pid>] 或 result.summary 且指针可解析；evidence 每条含非空 paragraph_id 与 quote
- [ ] C14 每个 ledger 的 kind/original/new/rule_id 与对应 changelog 条目相等且挂在正确字段；该行每条非 merge 变更都内嵌了 ledger

## B. 流程与语义（人工/模型复核）

- [ ] 第0步已先落骨架，最终 result.json 可解析、契约键齐全
- [ ] 规则来自 /app/work/rules.json（或内联等价），六类编号齐全且每条有 rationale/on_fail
- [ ] 未知单位/不可解析值：原值保留、pending + dirty_values 同号，未猜换算
- [ ] 缺失记号→空缺（missing_report），未编造；越界只标记（anomalies）
- [ ] 重复合并仅当判定键全同且值相容（含条件指纹/source）；同键异值进 conflicts 不合并
- [ ] 同义冲突未归一，双向登记 pending
- [ ] 脚本不可用/运行中断时仍交付 result.json 且 status 如实
- [ ] 示例/示意数据均标注"示意，非正式答案"，未把示意输出当正式案例结果
- [ ] 预算 ≥40% 时已跑 `gain_probe.py --result ... --emit-into` 写回 gain_evidence；不足则写 available=false
- [ ] GITHUB_URL.txt 第一行为未登录可打开的 GitHub 链接；无账号凭证/API Key

## C. 最小运行清单（在本包 submission/ 目录可直接复跑，全部 exit 0）

```bash
python3 scripts/clean_run.py skeleton --case examples/example-case.json --outdir /tmp/demo_out
python3 scripts/clean_run.py profile  --case examples/example-case.json --out /tmp/profile.json
python3 scripts/clean_run.py run      --case examples/example-case.json --rules examples/example-rules.json --outdir /tmp/demo_out
python3 scripts/clean_run.py check    --result /tmp/demo_out/result.json --case examples/example-case.json --out /tmp/check.json
python3 scripts/gain_probe.py --selftest --out /tmp/gain.json
```
