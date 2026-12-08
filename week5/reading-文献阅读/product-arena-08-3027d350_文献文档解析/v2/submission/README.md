# PDF 文献解析 Skill（pdf-paper-parse）— v2

## 一句话

用「确定性脚本 + 模型判断」的纯标准库管线，把科研 PDF 解析成**带页码、页坐标、可回证**的结构化结果：文字层提取（含 ToUnicode CMap 连字/希腊字母修复）、双栏重排、页眉页脚剥离、章节/图注/参考文献切分、表格网格重建、公式线保真，读不出的如实标 no_text_layer。

## v1→v2 改进（诊断与根因）

| 问题 | v1 状态 | v2 改动 |
| - | - | - |
| 只有 SKILL.md + 规则文档，无脚本，"实际效果 40 分"无法机械验证 | 纯方法论文档 | 新增 6 个纯标准库脚本，确定性产出 |
| 无 ToUnicode CMap 解码 → 连字 fi/fl、希腊字母、标题乱码 | 缺失 | pdf_extract 新增 CMap（bfchar/bfrange）字体补丁 |
| 无页坐标、页码按对象号近似 | grok 有坐标但页码不准 | 按 /Type/Page + /Contents 逐页映射，Tm/Td/TD/T* 精确坐标 |
| 无表格结构解析（「拆得清」高分点） | 缺失 | table_parse.py 矩形算子网格重建 |
| 增益无实据 | 无 | gain_probe 正常/退化双跑 + 三类污染反例 |

## 目录

```
submission/
├── SKILL.md                 # 技能本体（五步流程）
├── scripts/
│   ├── build_skeleton.py    # 落 result.json 骨架 + 契约台账
│   ├── pdf_extract.py       # 文本层提取 + 页坐标 + ToUnicode + 十六进制/UTF16 串
│   ├── pdf_structure.py     # 结构解析 + 双栏重排 + 章节/图注/参考文献 + 回填
│   ├── table_parse.py       # 矩形算子网格表格
│   ├── verify_check.py      # 机械复核（契约/提取/结构/回证/同源）
│   └── gain_probe.py        # 正常/退化双跑 + 污染反例
├── resources/
│   ├── parsing-rules.md     # 跨页合并、题注配对、双栏顺序细则
│   └── result-template.json # result.json 骨架
├── examples/                # 合成示意（非正式案例）
└── GITHUB_URL.txt
```

## 依赖与运行

零第三方依赖，仅 Python 3.12 标准库。Harbor 契约 64 请求/900 秒；确定性脚本 0 请求。

## 调用步骤

```bash
# Step0 落骨架
python3 scripts/build_skeleton.py --case /input/case.json --input-root /input \
  --out /app/output/result.json --work-dir /app/work
# Step1 文本层提取（含 ToUnicode + 页坐标）
python3 scripts/pdf_extract.py --input-root /input --out-dir /app/work/pages
# Step2 结构解析（自动回填 result.json）
python3 scripts/pdf_structure.py --pages-dir /app/work/pages --out-dir /app/output
# Step3 表格网格（可选）
python3 scripts/table_parse.py --pdf <pdf> --pages-dir /app/work/pages --out-dir /app/output
# Step4 自检
python3 scripts/verify_check.py --result /app/output/result.json \
  --case /input/case.json --pages-dir /app/work/pages --out-dir /app/output --emit-into
# 可选增益
python3 scripts/gain_probe.py --structure /app/output/pdf_structure.json --emit-into
```

## 四问对应

1. **提得全**：正文/图注/表注/脚注/参考文献逐字提取；页眉页脚/页码剔除以 header_footer_removed 计数。
2. **排得对**：双栏 x 聚类分栏重排（左→右），two_column_pages 计数。
3. **拆得清**：多级标题 + 中文编章标题识别、图/表题注分类、参考文献切分、公式线（运算符/希腊字母）原样保留、矩形网格表格。
4. **核得回**：每块带 page + (x,y)；不可解码字符计数进 uncertainty；无文字层标 no_text_layer。

## 限制与失败处理

- 只解析文本层 PDF（FlateDecode/LZW/ASCII85）；扫描图标注、不 OCR。
- 表格为矩形网格骨架，跨页续表/合并单元格最佳努力，不虚构。
- 失败也交付：所有脚本退出码恒 0；加密 PDF 如实报 failed。
- 增益证据是校验层正常/退化对照，非平台白板对照。

## 复用

换场景只需调整 `pdf_structure.py` 顶部的 HEADING_RE / CN_HEADING_RE 标题模式与 `pdf_extract.py` 的字体解码；管线结构不变。