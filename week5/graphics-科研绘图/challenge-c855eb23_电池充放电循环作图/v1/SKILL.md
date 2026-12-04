---
name: battery-cycle-plot
description: Generate charge-discharge and cycling-performance figures from battery test records. Reads a CSV test log (tolerating column-name variants) and a JSON plotting config, identifies charge/discharge steps and valid cycles, converts to specific capacity using the given active mass and unit, and computes cycle number, capacity retention and coulombic efficiency strictly following the config. Handles missing data honestly (never fabricates measurements) and outputs figure.svg plus result.json. Use when the task asks to plot battery charge-discharge and cycling performance from CSV records and a JSON config.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架（case_id + output_contract 全字段，status=partial）。
2. **工步识别正确**：从 CSV 正确识别充电/放电工步与有效循环阶段，不认错阶段。
3. **单位换算正确**：按配置给定的活性物质量及单位，正确换算比容量（mAh/g）。
4. **指标严格按配置**：循环编号、容量保持率基准、容量类型、库仑效率定义严格服从 JSON 配置，不擅自改口径。
5. **缺失不补造**：数据缺失合理处理（跳过/标注），严禁凭空补造测量结果。
6. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
7. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾。

## 定位与约定
锁定子场景：给定电池测试 CSV + JSON 作图配置，生成准确的充放电与循环性能图（figure.svg）。
- 脚本调用（平台约定）：`python3 plot_cycles.py <数据.csv> <要求.json> <输出目录>`
- 输入：CSV（列名变体）+ 配置 JSON（活性物质量/单位/目标循环/保持率基准/容量类型/库仑效率定义/图宽）。
- 工作区：`/app/work`；产物：`/app/output/figure.svg`（PNG 可选）+ result.json。预算 64 请求/900 秒；仅标准库。
- 脚本用 `find /skills /app -name plot_cycles.py` 动态定位。

## 六步流程

### Step 0 — 读契约落骨架（1 次响应，必做）
读 case.json 抄 case_id + output_contract 全键，手写 result.json 骨架。

### Step 1 — 读配置与 CSV（1 次脚本，必做）
```bash
python3 <skills>/scripts/plot_cycles.py <数据.csv> <要求.json> /app/work/plot_pass1
```
脚本识别列名变体、读配置、解析循环，产出 plot_result.json（列识别 + 循环解析结果）。

### Step 2 — 核对工步与换算（1 次响应，必做）
读 plot_result.json 核对：充放电工步识别是否正确、单位换算是否正确、指标口径是否与配置一致。发现问题在 SKILL 流程内修正后重跑。

### Step 3 — 生成图稿（1 次脚本，必做）
```bash
python3 <skills>/scripts/plot_cycles.py <数据.csv> <要求.json> /app/output
```
生成 figure.svg。核对曲线与标注是否对应数据。

### Step 4 — 自检（1 次响应，必做）
核对：循环/工步识别正确、比容量换算正确、保持率/库仑效率按配置、缺失数据处理合理、图稿标注与数据一致。

### Step 5 — 写 result.json 全字段并交付（1 次响应，必做）
填齐 output_contract 全字段：case_id、status、figure（路径）、metrics（循环/保持率/库仑效率）、compliance_checks、exceptions、uncertainties。status 如实。

## 输出 schema（result.json 顶层契约字段 + 核心键）
```json
{
  "case_id":"…","status":"answered|partial|input_error",
  "result":{
    "figure":"/app/output/figure.svg",
    "metrics":{"cycles":20,"capacity_type":"discharge","retention":0.85,"ce":98.5},
    "compliance_checks":{"step_identification":"enforced","unit_conversion":"enforced","metric_config":"enforced","checks":[]},
    "run_status":{"state":"success","reason":null}
  },
  "uncertainties":{"summary":"…"},"changelog":[]
}
```

## 校验器会抓的错（plot_cycles.py）
1. 无有效循环数据；2. 列名无法识别；3. 脚本异常。

## 异常处置
| 场景 | 处置 |
|---|---|
| CSV 列名无法识别 | 记 exceptions，报告识别到的列，不臆造映射 |
| 数据缺失 | 跳过缺失点并标注，不补造测量结果 |
| 配置口径矛盾 | 以配置为准，矛盾处记 exceptions |
| 预算不足 | 已生成图保留，未完成部分标 unchecked，status=partial |

## 已知限制
- 缺失不补造测量结果；不擅自改配置口径。
- 不保证支持所有电池测试仪的私有原始格式。
- examples/ 为合成示意（虚构），非正式答案。
