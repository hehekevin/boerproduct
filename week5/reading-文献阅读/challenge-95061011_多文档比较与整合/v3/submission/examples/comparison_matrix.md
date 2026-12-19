# 多文档共同字段比较矩阵（comparison matrix）

- case_id: syn-cmp-001
- status: success
- 文档：D01, D02, D03
- 字段数：12；格数：36
- 每格格式：`值 [单位] (status; 定位)`；not_reported 表示原文未报告，not_comparable 表示有值但口径不可比

| field_id | 定义 | D01 | D02 | D03 |
|---|---|---|---|---|
| research_object | 研究对象与反应体系 | g-C3N4 composites for methylene blue removal from water [reported] (p1-3@D01; 可比性见 comparability) | TiO2 photocatalytic degradation of methylene blue under UV light [reported] (p1-3@D02; 可比性见 comparability) | graphitic carbon nitride for methyl orange removal [reported] (p1-3@D03; 可比性见 comparability) |
| target_pollutant | 目标污染物 | methylene blue [reported] (p1-5@D01; 可比性见 comparability) | methylene blue [reported] (p1-7@D02; 可比性见 comparability) | methyl orange [reported] (p1-5@D03; 可比性见 comparability) |
| material_system | 催化材料体系 | graphitic carbon nitride (g-C3N4) composite [reported] (p1-5@D01; 可比性见 comparability) | commercial TiO2 [reported] (p1-7@D02; 可比性见 comparability) | graphitic carbon nitride [reported] (p1-7@D03; 可比性见 comparability) |
| sample_size | 实验样本量/重复数 | 3 replicates [reported] (p1-7@D01; 可比性见 comparability) | not_reported（原文未报告） | 3 replicates [reported] (p1-7@D03; 可比性见 comparability) |
| method | 实验方法/光源/催化剂投加 | thermal polymerization 550 °C; 50 mg catalyst in 100 mL; 300 W xenon lamp [reported] (p1-7@D01; 可比性见 comparability) | 20 mg TiO2 in 100 mL; 15 W UV lamp; no filter [reported] (p1-7@D02; 可比性见 comparability) | 40 mg catalyst in 100 mL; 300 W xenon lamp; visible light [reported] (p1-7@D03; 可比性见 comparability) |
| experimental_conditions | 实验条件（pH、温度、浓度等） | pH 7; visible light; 60 min; 10 mg/L MB [reported] (p1-3@D01; 可比性见 comparability) | pH 3; 25 °C; 20 mg/L MB; 60 min [reported] (p1-7@D02; 可比性见 comparability) | pH 6; visible light; 90 min; 15 mg/L MO [reported] (p1-9@D03; 可比性见 comparability) |
| budget | 成本或能耗约束 | 12 USD/kg [reported] (p1-3@D01; 可比性见 comparability) | not_reported（原文未报告） | 8 USD/kg [reported] (p1-3@D03; 可比性见 comparability) |
| evaluation_metric | 评价指标 | removal efficiency % [reported] (p1-9@D01; 可比性见 comparability) | removal efficiency % [reported] (p1-3@D02; 可比性见 comparability) | removal efficiency % [reported] (p1-9@D03; 可比性见 comparability) |
| metric_value | 主要定量结果（原值+单位） | 92.5 % [reported] (p1-9@D01; 可比性见 comparability) | 64.0 % [not_comparable] (p1-3@D02; 不可比: 光源（15 W UV）与初始浓度（20 mg/L）同 D01（300 W 可见光，10 mg/L）不同，不可直接与 92.5 % 合并或排序) | 88.0 % [reported] (p1-9@D03; 可比性见 comparability) |
| metric_unit | 指标单位 | % [reported] (p1-9@D01; 可比性见 comparability) | % [reported] (p1-3@D02; 可比性见 comparability) | % [reported] (p1-9@D03; 可比性见 comparability) |
| main_finding | 主要结论及方向 | Graphitic carbon nitride composites outperform TiO2 for methylene blue removal under visible light. [reported] (p1-11@D01; 可比性见 comparability) | Under UV light at pH 3, TiO2 removal is limited to 64.0 %. Increasing pH decreased the degradation rate. [reported] (p1-9@D02; 可比性见 comparability) | Carbon nitride is effective for methyl orange removal. [reported] (p1-11@D03; 可比性见 comparability) |
| limitation | 局限性 | long-term stability was not reported [reported] (p1-11@D01; 可比性见 comparability) | visible-light performance is not reported [reported] (p1-11@D02; 可比性见 comparability) | regeneration cost was not evaluated [reported] (p1-11@D03; 可比性见 comparability) |

## 可比性（comparability）

```json
{
 "comparability_dimensions": [
  "metric",
  "units",
  "pollutant"
 ],
 "full_dimensions": [
  "metric",
  "units"
 ],
 "subset_dimensions": [
  "pollutant"
 ],
 "blocked_dimensions": [
  "task",
  "material",
  "budget"
 ],
 "verdicts": [
  {
   "dimension": "task",
   "verdict": "not_comparable",
   "fields": [
    "research_object"
   ],
   "classes": [
    {
     "key": "g c3n4 composites for methylene blue removal from water",
     "docs": [
      "D01"
     ],
     "size": 1
    },
    {
     "key": "graphitic carbon nitride for methyl orange removal",
     "docs": [
      "D03"
     ],
     "size": 1
    },
    {
     "key": "tio2 photocatalytic degradation of methylene blue under uv light",
     "docs": [
      "D02"
     ],
     "size": 1
    }
   ],
   "docs_with_values": [
    "D01",
    "D02",
    "D03"
   ],
   "unreported_docs": [],
   "comparable_docs": [],
   "reason": "每篇文档口径各异（3 种），无可比子集，禁止合并定量综合"
  },
  {
   "dimension": "metric",
   "verdict": "full",
   "fields": [
    "evaluation_metric",
    "metric_unit"
   ],
   "classes": [
    {
     "key": "removal efficiency | 去除率单位",
     "docs": [
      "D01",
      "D02",
      "D03"
     ],
     "size": 3
    }
   ],
   "docs_with_values": [
    "D01",
    "D02",
    "D03"
   ],
   "unreported_docs": [],
   "comparable_docs": [
    "D01",
    "D02",
    "D03"
   ],
   "reason": "3 篇文档在该维度口径一致（removal efficiency | 去除率单位）"
  },
  {
   "dimension": "units",
   "verdict": "full",
   "fields": [
    "metric_unit"
   ],
   "classes": [
    {
     "key": "去除率单位",
     "docs": [
      "D01",
      "D02",
      "D03"
     ],
     "size": 3
    }
   ],
   "docs_with_values": [
    "D01",
    "D02",
    "D03"
   ],
   "unreported_docs": [],
   "comparable_docs": [
    "D01",
    "D02",
    "D03"
   ],
   "reason": "3 篇文档在该维度口径一致（去除率单位）"
  },
  {
   "dimension": "material",
   "verdict": "not_comparable",
   "fields": [
    "material_system"
   ],
   "classes": [
    {
     "key": "commercial tio2",
     "docs": [
      "D02"
     ],
     "size": 1
    },
    {
     "key": "graphitic carbon nitride",
     "docs": [
      "D03"
     ],
     "size": 1
    },
    {
     "key": "graphitic carbon nitride composite",
     "docs": [
      "D01"
     ],
     "size": 1
    }
   ],
   "docs_with_values": [
    "D01",
    "D02",
    "D03"
   ],
   "unreported_docs": [],
   "comparable_docs": [],
   "reason": "每篇文档口径各异（3 种），无可比子集，禁止合并定量综合"
  },
  {
   "dimension": "pollutant",
   "verdict": "subset_only",
   "fields": [
    "target_pollutant"
   ],
   "classes": [
    {
     "key": "methylene blue",
     "docs": [
      "D01",
      "D02"
     ],
     "size": 2
    },
    {
     "key": "methyl orange",
     "docs": [
      "D03"
     ],
     "size": 1
    }
   ],
   "docs_with_values": [
    "D01",
    "D02",
    "D03"
   ],
   "unreported_docs": [],
   "comparable_docs": [
    "D01",
    "D02"
   ],
   "reason": "跨文档存在 2 种口径；仅同口径子集内可比：D01/D02=methylene blue"
  },
  {
   "dimension": "budget",
   "verdict": "not_comparable",
   "fields": [
    "budget"
   ],
   "classes": [
    {
     "key": "12",
     "docs": [
      "D01"
     ],
     "size": 1
    },
    {
     "key": "8",
     "docs": [
      "D03"
     ],
     "size": 1
    }
   ],
   "docs_with_values": [
    "D01",
    "D03"
   ],
   "unreported_docs": [
    "D02"
   ],
   "comparable_docs": [],
   "reason": "每篇文档口径各异（2 种），无可比子集，禁止合并定量综合"
  }
 ],
 "comparable_subset": [
  "D01",
  "D02"
 ],
 "comparable_pairs": [
  {
   "pair": [
    "D01",
    "D02"
   ],
   "same_dimensions": [
    "metric",
    "units",
    "pollutant"
   ],
   "different_dimensions": [
    "task",
    "material"
   ],
   "missing_dimensions": [
    "budget"
   ],
   "fully_comparable": false,
   "can_pool": false
  },
  {
   "pair": [
    "D01",
    "D03"
   ],
   "same_dimensions": [
    "metric",
    "units"
   ],
   "different_dimensions": [
    "task",
    "material",
    "pollutant",
    "budget"
   ],
   "missing_dimensions": [],
   "fully_comparable": false,
   "can_pool": false
  },
  {
   "pair": [
    "D02",
    "D03"
   ],
   "same_dimensions": [
    "metric",
    "units"
   ],
   "different_dimensions": [
    "task",
    "material",
    "pollutant"
   ],
   "missing_dimensions": [
    "budget"
   ],
   "fully_comparable": false,
   "can_pool": false
  }
 ],
 "pooled": false,
 "quantitative_pooling_allowed": false,
 "note": "pooled 恒 false；仅当六维全部 full 时才允许定量合并（quantitative_pooling_allowed=true），否则只能在同一等价类子集内比较，不同数据集/污染物/材料/口径不合并。"
}
```
