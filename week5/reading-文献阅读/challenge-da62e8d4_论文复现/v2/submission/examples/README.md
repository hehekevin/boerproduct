# examples — 合成示意材料（非正式答案）

本目录全部为**合成的示意材料**，用来自测整条链路，不是任何真实论文/案例的答案：

| 文件 | 说明 |
|---|---|
| `example-case.json` | 合成案例 `demo-repro-001`：论文声明 RMSE=0.031（容差 ±10%），候选 method_a（二次）、method_b（一阶） |
| `paper-excerpt.md` | 合成论文摘录（供 C11 逐字回证用，含 `we adopt a second-order polynomial (degree=2)` 与 `Table 1 reports RMSE 0.031`） |
| `declared_tolerances.json` | 事前容差声明（RMSE ±10%），供 C8 比对 |
| `example-result.json` | 示意输出（含 6 条 claims，覆盖 6 处可复算数字；`verdict=partially_reproduced`） |

```bash
python3 scripts/verify_check.py --result examples/example-result.json --case examples/example-case.json \
  --input-root examples --tolerances examples/declared_tolerances.json --out /tmp/vc.json
python3 scripts/schema_guard.py --result examples/example-result.json --case examples/example-case.json
python3 scripts/gain_probe.py --selftest --out /tmp/gain.json
```

自检时 `verify_check` 会把被校验的 result 自身排除出证据池（`--result` 路径自动排除），避免"自己回证自己"。
