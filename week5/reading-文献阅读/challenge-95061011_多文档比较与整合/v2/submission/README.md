# doc-compare-r4 — 多文档比较与整合 Skill（r4 脚本先行增强版）

面向"同一研究问题的多篇论文"，产出**可逐格回溯的两两比较矩阵 + 共同字段比较矩阵 + 冲突归因**。
相对 r3 的核心增强：新增确定性引擎 `compare_engine.py`，把「矩阵组装 / 六维可比性 / 方向冲突归因候选」
三项机械动作下沉为脚本（恒 0 模型请求），模型预算只留给语义抽取与冲突裁决；并补 `gain_probe.py`
增益双跑，用真跑出来的 delta 证明机检价值。

## 文件清单

| 文件 | 作用 |
|------|------|
| `SKILL.md` | Skill 本体：强制执行协议 + 线性五步 + 输出 schema + 校验器抓错清单 + 异常处置 |
| `scripts/compare_engine.py` | 确定性引擎：`--matrix` 组装矩阵补缺格 / `--comparable` 六维可比性 / `--conflicts` 方向冲突归因候选（0 模型请求） |
| `scripts/check_result.py` | 结构校验器（合并版，三级容错）：覆盖/引文/pairwise 双引文/冲突归因/混池检测/coverage 一致性 |
| `scripts/gain_probe.py` | 增益对照双跑 + 五类污染反例自测，写 result.gain_evidence |
| `resources/field_dictionary.json` | 七组字段字典模板 + 枚举定义（可复用） |
| `resources/example-workorder.json` | 合成比较工单示例（2 文档 × 5 字段 × 6 维度） |
| `resources/example-result.json` | 示意输出（**非正式答案**，仅说明接口） |
| `worklog.md` | 重设计动作记录 |

## 快速使用（他人复用）

1. 把 Skill 安装到 `/skills/weekly-skill`（脚本路径相应调整）。
2. Agent 按 SKILL.md 五步流程执行：抄契约落骨架 → 字段字典 → 逐格抽取 papers.json →
   脚本先行组装 + 模型裁决 → 校验收尾。每步之后 result.json 始终存在且可解析。
3. 机械活（矩阵/可比/冲突候选）全部走 compare_engine.py，不手工手写。

## 本地自测

```bash
cd submission
# ① 引擎三子命令自检（用合成 papers.json）
python scripts/compare_engine.py --matrix resources/../scripts/../resources/papers-demo.json 2>/dev/null || \
  python - <<'PY'
import json
papers={"documents":[{"source_document_id":"A"},{"source_document_id":"B"}],
 "fields":[{"field_id":"research_object"},{"field_id":"material_system"}],
 "comparison_dimensions":["task","metric","units","material","pollutant","budget"],
 "cells":[
  {"field_id":"research_object","source_document_id":"A","value":"甲基蓝","units":"","context":"配水",
   "cell_status":"reported","evidence":{"source_document_id":"A","paragraph_id":"p02","quote":"研究甲基蓝吸附"}},
  {"field_id":"research_object","source_document_id":"B","value":"甲基蓝","units":"","context":"配水",
   "cell_status":"reported","evidence":{"source_document_id":"B","paragraph_id":"p01","quote":"考察甲基蓝吸附"}},
  {"field_id":"material_system","source_document_id":"A","value":"MOF","units":"","context":"自制",
   "cell_status":"reported","evidence":{"source_document_id":"A","paragraph_id":"p03","quote":"采用 MOF 吸附剂"}},
  {"field_id":"material_system","source_document_id":"B","value":"GAC","units":"","context":"市购",
   "cell_status":"reported","evidence":{"source_document_id":"B","paragraph_id":"p02","quote":"市售活性炭"}}]}
open("resources/papers-demo.json","w",encoding="utf-8").write(json.dumps(papers,ensure_ascii=False))
print("papers-demo.json written")
PY
python scripts/compare_engine.py --matrix resources/papers-demo.json
python scripts/compare_engine.py --comparable resources/papers-demo.json
python scripts/compare_engine.py --conflicts resources/papers-demo.json

# ② 结构校验 + 增益双跑
python scripts/check_result.py --result resources/example-result.json \
  --workorder resources/example-workorder.json --out /tmp/check_report.json
python scripts/gain_probe.py --papers resources/papers-demo.json \
  --result resources/example-result.json
# 预期：check_result PASS；gain_probe caught_pollution=5 total_pollution=5
```

## 最小调用示例（标注示意）

输入（合成工单，节选 `resources/example-workorder.json`）：documents DOC-A（MOF 吸附甲基蓝）/ DOC-B（活性炭吸附甲基蓝），fields 5 个，六维可比性。

示意输出节选（完整见 `resources/example-result.json`，**非正式答案**）：
- matrix 格：`{"field_id":"max_adsorption_capacity","source_document_id":"DOC-A","value":312.5,"units":"mg/g","cell_status":"reported","evidence":{"quote":"…312.5 mg/g"}}`
- pairwise：`{"pair":["DOC-A","DOC-B"],"dimension":"material","verdict":"different","evidence":[DOC-A 引文,DOC-B 引文]}`
- conflicts：`{"what":"吸附量差异","attribution_dimension":"object","quotes":[双方引文]}`

## 适用范围与限制

- 5-10 篇论文规模稳定；pairwise 记录数 = 文档对数 × 维度数（10 篇 × 6 维 = 270 条）。
- 依赖语料段落编号；无编号文档按章节标题定位，粒度下降（如实记录）。
- 仅 1 篇文档不构成比较，pairwise 置空、status=partial。
- 方向冲突归因是「引擎候选 + 模型裁决」两步；无法裁决时保留 unattributable 并记 human_review。
- 环境依赖：Python 3 标准库，无第三方包。

## 维护

- 版本：r4（2026-11）。变更记录见 `worklog.md`。
- 校验器异常一律降级不崩溃；FAIL 时按打印清单逐条回填后重跑。