# exp-param-optimize — 实验参数优化建议 Skill（v2 候选方案比较增强版）

面向"给定研究目标 + 材料 + 前瞻性合同，产出可执行参数方案"，交付**关键参数可行域 + 响应指标 + 搜索策略 + 成本权衡 + 3 候选方案比较推荐**。

相对 v1 的核心增强（v1 只拿 5 分）：v1 只有单一 `parameters[]` 判可行性，**缺题面明确要求的「候选方案比较」**。v2 新增 `plan_compare.py`，把「3 候选方案真实算术 audit / 统一可比字段两两对比 / 确定性推荐 / 成本分解」下沉为脚本（恒 0 模型请求），复用 v1 `param_check.py` 的受限 AST 求值器做真算术；并补 `gain_probe.py` 增益双跑。

## 文件清单

| 文件 | 作用 |
|------|------|
| `SKILL.md` | Skill 本体：强制执行协议 + 五步流程 + 输出 schema + 校验抓错清单 |
| `scripts/build_skeleton.py` | 落 result.json 骨架（含 candidate_plans/plan_compare）+ 脚本标志文件 |
| `scripts/plan_compare.py` | **v2 新增**：`--audit-plans`（域+约束 AST 真求值）/ `--compare` / `--recommend` / `--cost` |
| `scripts/param_check.py` | 受限 AST 求值器（复用 v1）：单一方案当前值落域 + 约束真求值 |
| `scripts/verify_check.py` | 机检：四方面覆盖 + 候选比较 + 数字回证 + verdict 一致性 |
| `scripts/gain_probe.py` | **v2 新增**：正常 vs 退化双跑 + 四类污染反例 |
| `examples/example-case.json` / `example-plans.json` / `example-result.json` | 合成示例（**非正式答案**） |
| `worklog.md` | 重设计动作记录 |

## 快速使用（他人复用）

1. Agent 按 SKILL.md 五步流程执行：落骨架 → 识别参数+候选方案 → plan_compare 真实算术比较 → param_check + 成文方案 → gain 双跑 + 校验。
2. 机械活（audit/compare/recommend/cost）全部走 plan_compare.py，不手工手写 ranking。

## 本地自测

```bash
cd submission
python3 scripts/plan_compare.py --audit-plans examples/example-plans.json
python3 scripts/plan_compare.py --compare examples/example-plans.json
python3 scripts/plan_compare.py --cost examples/example-plans.json
python3 scripts/plan_compare.py --recommend examples/example-plans.json
python3 scripts/verify_check.py --result examples/example-result.json --out /tmp/verify_check.json
python3 scripts/gain_probe.py --result examples/example-result.json
# 预期：audit 3 方案全 feasible；recommend 推荐 C（成本最低）；verify PASS；gain caught_pollution=4
```

## 边界说明

- 比较推荐是「可行 > 约束满足 > 成本低」的确定性规则，非多目标帕累托最优化。
- gain_probe 是校验层两模式对照，非平台白板对照；平台对照由平台生成。
- 可行域取自输入登记，属前瞻性规划口径，不冒充实测数据或供应商报价。