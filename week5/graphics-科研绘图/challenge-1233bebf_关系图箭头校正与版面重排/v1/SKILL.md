---
name: relation-diagram-fix-relayout
description: Fix arrow connections and re-layout a relationship diagram (flowchart / framework / mechanism schematic). Reads the case's node list and correct relation list (source-to-target direction and meaning are given by the input), corrects wrong arrows and flipped directions, and re-arranges nodes/labels to a target layout (e.g. horizontal to vertical) so the result is clear and uncluttered. Preserves all nodes, labels and relations — never deletes content to free space. Emits the corrected figure image, a change note, and a result.json satisfying the output_contract. Use when the task asks to fix arrows and re-layout an existing relationship figure while keeping the scientific relations intact.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架（case_id + output_contract 全字段，暂无法产出填 unknown/[]，status=partial）。
2. **正确关系以输入为准**：节点与关系的正确连接、箭头方向、含义**全部由输入给出**，Skill 只做照抄与落实，不发现新关系、不判断新结论。
3. **内容守恒**：重排不得删除任何节点、标签或关系。节点数、边数、每个标签文字必须与输入一致。
4. **箭头方向核对**：每条边 source→target 必须与输入的正确关系清单一致，方向画反、连错对象、多连少连都要检出。
5. **真实产物**：产出修改后的关系图图片（生图模型生成）+ 修改说明，写 result.json。
6. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
7. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾。

## 定位与约定
锁定子场景：给定一张已有关系图（图片）+ 节点与关系清单（正确连接、箭头方向、含义由输入给）+ 目标版面要求，完成**箭头校正 + 版面重排**。修正连错/画反的箭头，横竖版切换时重排节点避免遮挡，但完整保留全部科学关系。
- 输入：`/input/case.json`（原图 + nodes[] + edges[]/relations[] + 目标版面 + output_contract）、`task.md`、可能的 artifacts/ 素材。
- 工作区：`/app/work`；产物：`/app/output/`（修改后图 + 修改说明 + result.json）。预算 64 请求/900 秒；仅标准库。
- 脚本用 `find /skills /app -name relation_check.py` 动态定位。

## 六步流程

### Step 0 — 读契约抄关系清单落骨架（1 次脚本，必做）
```bash
python3 <skills>/scripts/relation_check.py build --case /input/case.json --out /app/work/relations.json
```
- 抄 case_id + output_contract 全键，手写 result.json 骨架。
- relations.json = 正确节点清单 + 正确边清单（source→target + 方向/含义）+ 目标版面。

### Step 1 — 梳理正确关系与目标版面（1 次响应，必做）
- 从输入抄录：全部节点（名称逐字）+ 每条边（上游→下游 + 方向 + 含义）+ 目标版面（横版/竖版/指定排列）。
- 记录原图已有的箭头错误（连错对象/方向画反）作为待修正项。

### Step 2 — 规划重排（1 次响应，必做）
按目标版面规划节点位置：横版→竖版时按关系流向分层排列（上游在上/左，下游在下/右），避免连线交叉与文字遮挡。**不删除、不合并节点腾空间**。

### Step 3 — 生成修正图（1-2 次响应，必做）
调用生图模型按规划重绘：修正箭头方向与连接端点，重排节点/标签位置。产出图片写 `/app/output/figure.png`（或 case 要求的格式）。

### Step 4 — 关系核对（1 次脚本，必做）
把重排后的节点清单与边清单（source→target）写进 `result.nodes` / `result.edges`，然后：
```bash
python3 <skills>/scripts/relation_check.py check --relations /app/work/relations.json \
  --result /app/output/result.json --out /app/work/relation_check.json
```
校验节点守恒 + 边方向一致。FAIL 按 problems 修复→重跑。

### Step 5 — 写 result.json 全字段并交付（1 次响应，必做）
填齐 output_contract 全字段：case_id、status、delivered_figure（路径）、nodes、edges、change_note（改了哪些箭头/重排说明）、compliance_checks（Step 4 结果）、exceptions、uncertainties。status 如实。

## 输出 schema（result.json 顶层契约字段 + 核心键）
```json
{
  "case_id":"…","status":"answered|partial|input_error",
  "result":{
    "delivered_figure":"/app/output/figure.png",
    "nodes":[{"id":"N1","label":"…"}],
    "edges":[{"source":"N1","target":"N2","direction":"激活","fixed":true}],
    "change_note":"修正了 N3→N4 的反向箭头；横版改竖版按流向分层重排",
    "compliance_checks":{"node_conservation":"enforced","edge_direction":"enforced","checks":[]},
    "run_status":{"state":"success","reason":null}
  },
  "uncertainties":{"summary":"…"},"changelog":[]
}
```

## 校验器会抓的错（relation_check.py check）
1. 缺失节点/擅自新增节点；2. 箭头方向画反（交付 source→target 与输入相反）；3. 缺失关系/擅自新增关系；4. 交付结果缺少节点/边清单。

## 异常处置
| 场景 | 处置 |
|---|---|
| 原图无法解析 | 以输入的节点/关系清单为准重建，不臆造原图看不清的内容 |
| 关系清单缺失 | 记 exceptions，不做关系推理，status=partial |
| 生图失败 | 保留已有中间结果，标 partial，exceptions 记失败点 |
| 预算不足 | 已修正部分保留，未处理标 unchecked，status=partial |

## 已知限制
- 正确关系完全由输入提供，不发现新机制、不判断新结论。
- 重排不得靠删除节点/标签/关系腾空间。
- 图片为生图模型产物，矢量可编辑性非本题硬要求。
- examples/ 为合成示意（虚构），非正式答案。
