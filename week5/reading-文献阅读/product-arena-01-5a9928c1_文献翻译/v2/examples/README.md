# examples — 最小调用示例（示意，非正式案例答案）

> 说明：平台在正式评测时使用组织方固定的 3 个案例（`/input/case.json` + `task.md` + 材料）。这里给出的是本包在**合成 2 页文本层 PDF** 上实跑得到的一组输入/输出，用于说明接口与完整流程；**示意输出，不冒充正式案例结果**，合成 PDF 不随包分发（文本类文件限制）。

## 文件

| 文件 | 说明 |
|---|---|
| `example-case.json` | 输入契约示意：`case_id="demo-trans-001"`，`output_contract` 5 个键 `translated_units/glossary/bilingual_md/verification/status`（运行期由平台提供，值以实际 case 为准） |
| `example-result.json` | 实跑产物 `/app/output/result.json`（27 单元 / 24 译 / 3 占位符回填 / 4 locked 术语 / 1 pending、status=success、validator_verdict=PASS、14 项 self_check、gates 六门全 true、gain_evidence 完整） |

## 复现步骤（任意目录，S=<skills>/scripts）

```bash
# 材料：/input/paper.pdf（2 页文本层 PDF，含标题/摘要/两节正文/图注/表注/公式/参考文献/三行纯数值）
python3 $S/build_skeleton.py --case /input/case.json --input-root /input --out /app/output/result.json --work-dir /app/work
python3 $S/segment_units.py  --input-root /input --work-dir /app/work
python3 $S/glossary_tool.py candidates --units /app/work/units.json --out /app/work/glossary_candidates.csv
# 模型据候选写 /app/work/glossary.csv（示例 5 条：solid-state electrolyte/coating/ionic conductivity/dendrite 为 locked，ball milling 为 pending）
python3 $S/glossary_tool.py lock --glossary /app/work/glossary.csv --units /app/work/units.json \
        --out /app/output/glossary.csv --report /app/work/glossary_lock_report.json
python3 $S/protect_fill.py protect --units /app/work/units.json --out /app/work/units_protected.json --map /app/work/protect_map.json
python3 $S/glossary_tool.py audit --glossary /app/output/glossary.csv --units /app/work/units.json \
        --protected /app/work/units_protected.json --out /app/work/prompt_batches.json
# 模型按批翻译写 /app/work/draft.json（示例 24 段中文；纯数值行写占位符 ⟪N01⟫/⟪N02⟫/⟪N03⟫ 由 restore 回填）
python3 $S/protect_fill.py restore --draft /app/work/draft.json --units /app/work/units.json \
        --map /app/work/protect_map.json --glossary /app/output/glossary.csv \
        --out /app/output/bilingual.md --report /app/work/restore_report.json --result /app/output/result.json
python3 $S/verify_check.py --result /app/output/result.json --units /app/work/units.json \
        --bilingual /app/output/bilingual.md --glossary /app/output/glossary.csv --case /input/case.json \
        --protected /app/work/units_protected.json --out-dir /app/output --emit-into
python3 $S/gain_probe.py --result /app/output/result.json --units /app/work/units.json \
        --bilingual /app/output/bilingual.md --glossary /app/output/glossary.csv --case /input/case.json \
        --protected /app/work/units_protected.json --out-dir /app/output --emit-into
```

## 示例实测指标

- 分段：27 单元（title 1 / section 6 / paragraph 14 / figure_caption 2 / table_caption 1 / equation 1 / reference 2），hf_removed=4，chars=1028
- 术语：候选 7 → 5 条入表，locked 4 / pending 1，errors=[] conflicts=[] ok=true（pending 自动登记 uncertainty）
- 占位符：3 个（P014/P015/P016 纯数值行 `1.2/2.8/2.1`），回填 3/3，残留 0
- 校验：PASS 14/14 applied，gates 全 true，数字 30/30、引用 2/2、锁定术语 11 处
- 增益：normal PASS(14) / degraded PASS(3)，delta_checks_executed=11；污染 11/11 抓到、退化漏检 10/11；边界 3/3
- 规模：result.json ≈14KB（含 gain_evidence），bilingual.md ≈4.6KB
