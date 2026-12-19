# examples/ — 示意夹具（合成数据，非正式案例结果）

| 文件 | 作用 |
|------|------|
| `example-case.json` | 合成输入：6 行抽取记录，覆盖字段映射/同义归一/标量与区间换算/重复记录合并/科学冲突/未知单位脏值/缺失记号七类情形 |
| `example-rules.json` | 示意规则：`resources/rules-template.json` 实例化 + FM04（cap_ug_g→value），MM01 字段按宽表收敛为 value/condition |
| `example-result.json` | 由上述两文件**实际运行** r4 引擎产出的示意结果，含 `verification`（C1–C14 全过）与 `gain_evidence`（消融/污染/边界实跑数字） |

## 复现命令（在包根目录执行，退出码均为 0）

```bash
python3 scripts/clean_run.py skeleton --case examples/example-case.json --outdir /tmp/demo_out
python3 scripts/clean_run.py profile  --case examples/example-case.json --out /tmp/profile.json
python3 scripts/clean_run.py run      --case examples/example-case.json --rules examples/example-rules.json --outdir /tmp/demo_out
python3 scripts/clean_run.py check    --result /tmp/demo_out/result.json --case examples/example-case.json --emit-into --out /tmp/check.json
python3 scripts/gain_probe.py --result /tmp/demo_out/result.json --case examples/example-case.json --emit-into --out /tmp/gain.json
```

## 示意结果演示了什么（对照 `example-result.json`）

- r1/r2：FM04 映射 + UC01 换算 `250 ug/g → 0.25 mg/g`（trace 可复算）+ SN01/SN02 归一（Pb(II)/lead ion→Pb2+，q_e/capacity→adsorption_capacity）→ 判定键与条件指纹全同且值相容 → **合并**（r2 merge 入 r1）。
- r3：`12 xyz` 未知单位 → 原值保留 + pending P0001 + `dirty_values` 同号登记。
- r4：`3.1-4.4 mg/L` 区间双端换算 `→ 0.0031–0.0044 g/L`（不取中点，ends 可复算）。
- r5：与 r1 判定键相同但值不一致（0.25 vs 0.41 mg/g）→ **冲突只登记不合并**（conflicts + pending P0002）。
- r6：`ND` 缺失记号 → 空缺（missing_report），不编造。

> 全部为示意数据与示意输出；正式结果以平台 3 个固定案例实际运行产出为准，本包不预置正式答案。
