# 文献知识图谱构建 Skill（lit-kg-builder）— v2

## 一句话

用「模型做语义抽取 + 脚本做机械复核」的确定性管线，把论文转成**带证据、可回证、可查询**的知识图谱：每个实体/关系都挂 source_id + JATS paragraph_id + 逐字原文短引，四类查询真实执行，正常/退化双跑量化机检增益。

## v1→v2 改进（诊断与根因）

| 问题 | v1 状态 | v2 改动 |
| - | - | - |
| 方法论齐全但无脚本，实际效果无法被机械复核 | 只有 SKILL.md + resources 文档 | 新增 5 个纯标准库脚本，确定性产出 CSV/JSON，verify_check 逐项机检 |
| grok 硬编码领域正则（TiO2/XRD 等），真实论文必 0 命中 | — | 改用学术通用正则打底 + 优先吸收 LLM 精抽，不限领域 |
| 别名归一、来源绑定、消重、查询无机械保证 | 文字自述 | kg_extract 机械归一/消重/ambiguous 登记，kg_query 四类查询可回证 |
| 增益无实据 | 无 | gain_probe 正常 vs 退化双跑 + 四类污染反例 |

## 目录与文件

```
submission/
├── SKILL.md                    # 技能本体（五步流程 + 强制协议）
├── scripts/
│   ├── build_skeleton.py       # 输入盘点 + 落 result.json 骨架 + papers.json
│   ├── kg_extract.py           # 实体/关系抽取 + 别名归一 + 来源绑定 + CSV/JSON 导出
│   ├── kg_query.py             # Q1~Q4 图谱查询（≥3，附证据）
│   ├── verify_check.py         # 机械复核器（抽/连/对/查四问 + 契约）
│   └── gain_probe.py           # 正常/退化双跑 + 污染反例自测
├── resources/
│   ├── types.md                # 10 类实体 + 11 谓词方向规则
│   ├── triple-spec.md          # 三元组 schema + 证据定位 + 建边禁忌
│   ├── normalization.md        # 别名归一 + 跨篇消歧
│   ├── result-template.json    # result.json 模板
│   └── checklist.md            # 交付自检清单
├── examples/
│   └── example-case.json       # 合成示意输入（非正式案例）
└── GITHUB_URL.txt
```

## 依赖与运行

- 零第三方依赖，仅 Python 3.12 标准库（json/os/re/argparse/csv/copy）。
- Harbor 契约：64 模型请求 / 900 秒 / 16384 tokens；脚本确定性步骤 0 请求。

## 调用步骤

```bash
# Step0 落骨架 + 输入盘点
python3 scripts/build_skeleton.py --case /input/case.json --input-root /input \
  --out /app/output/result.json --work-dir /app/work
# Step1 语义抽取（模型读 papers.json 写 llm_entities.json / llm_triples.json）
# Step2 归一 + 绑定 + 导出
python3 scripts/kg_extract.py --work /app/work --out /app/output/result.json
# Step3 图谱查询
python3 scripts/kg_query.py --work /app/work --out /app/output/result.json
# Step4 自检
python3 scripts/verify_check.py --result /app/output/result.json \
  --case /input/case.json --work-dir /app/work --emit-into
# 可选：增益双跑
python3 scripts/gain_probe.py --result /app/output/result.json --work-dir /app/work --emit-into
```

## 输入输出

输入（按存在与否自适应）：`/input/case.json`、`task.md`、`corpus-manifest.json`、`material.json`、`primary-material.json`、`secondary-material.json`。

输出（`/app/output/`）：`result.json`（case_id + output_contract 全字段 + entities/triples/merges/conflicts/queries/ambiguous）、`nodes.csv`、`edges.csv`、`triples.json`。

## 最小调用示例

合成示意输入 `examples/example-case.json` 含两篇短文，跑通全链路后 `verify_check` 返回 PASS（示意输出，**非正式案例结果**）。

## 四问对应

1. **抽得准**：实体必须真实出现在论文（带 evidence），verify 检查证据段落与类型合法性。
2. **连得对**：谓词方向取自原文，共现/转述不建边，verify 检查谓词清单与幽灵引用。
3. **对得齐**：alias 归一消重，同名异义登记 ambiguous，跨篇同名默认不合并进 conflicts。
4. **查得到回得去**：Q1~Q4 查询附原文定位，verify 检查需 ≥3 查询且 quote 可回证。

## 限制与失败处理

- 不做 OCR、不推断缺失数据；扫描件如实标注，status 诚实。
- 位置是 JATS paragraph_id，非 PDF 页码，不编造页码。
- 失败也交付：所有脚本退出码恒 0，运行失败写 status=failed + status_reason。
- 增益证据是「校验层正常/退化两模式对照」，非平台白板对照。

## 复用

换学科只改 `resources/types.md` 的类型表与谓词表；`kg_extract.py` 的 `GENERIC_PATTERNS` 是泛化打底，不改流程。