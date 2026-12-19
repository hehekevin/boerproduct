# 示例目录（示意，非正式结果）

本目录是一组**最小可运行示例**，全部内容为示意的科研片段，**不是平台正式测试案例，也不是任何正式答案**；平台正式的 3 个固定案例由评测方提供，Skill 运行时读取 `/input/case.json` 与对应材料，不读取本目录。

| 文件 | 作用 |
|---|---|
| `example-case.json` | 输入契约示意：`case_id`、`output_contract.required_fields`（11 键）、单元号规则、标记规则 |
| `bilingual.md` | 双语对照示意：P1–P4 / F1 / E1 / R1 共 7 个单元，含 1 个 `[!UNCLEAR]` 示范（P4） |
| `glossary.csv` | 术语表示意：4 条 locked（adsorption/activated carbon/chemisorption/rate constant）+ 1 条 pending |
| `result.json` | 结构化结果示意：11 个契约字段 + 脚本回写的 `verification_auto` 与 `gain_evidence` |

## 复现命令（在提交包根目录执行）

```bash
python3 scripts/verify_alignment.py --bilingual examples/bilingual.md --glossary examples/glossary.csv \
  --result examples/result.json --case examples/example-case.json --json
python3 scripts/gain_probe.py --json
```

实测结果：核验器 `verdict=pass`、11/11、4 个闸门 `enforced`、术语一致率 `1.0`（9/9，locked 4 条）；增益探针 `verdict=pass`、污染注入 19/19（完整臂）对 15/19（`--ablate all` 消融臂）、边界 11/11。

## 在真实案例上怎么用

1. 把 `example-case.json` 换成平台 `/input/case.json`，把 `bilingual.md`/`glossary.csv` 换成 `/app/work`、`/app/output` 下的真实产物路径。
2. `result.json` 的 `status`、`stats`、`uncertainty`、`change_log` 按实际填写，`verification_auto`/`gain_evidence` 只由脚本 `--emit-into` 回写，不手写。
3. `example-case.json` 中的 `output_contract` 若与正式 case 不同，以正式 `/input/case.json` 为准（校验器从其中读取 `required_fields` 与 `case_id`）。
