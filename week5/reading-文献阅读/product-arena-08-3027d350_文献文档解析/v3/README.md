# PDF 文献解析 Skill（pdf-paper-parse）— v3

## 一句话

用「确定性脚本 + 模型判断」的纯标准库管线，把科研 PDF 解析成**带页码、坐标、可逐字回证**的结构化 `result.json`：
文本层提取（ToUnicode CMap 连字/希腊字母修复）→ 双栏重排 → 跨页页眉页脚剥离 → 章节/图注/参考文献/公式线切分 →
**`re` 矩形与 `m/l` 线段两路矢量线表格网格重建 + 单元格文本归属** → 14 项独立复算校验 → 增益双跑与污染反例。
读不出的如实标 `no_text_layer`，不 OCR、不编造。

## v2 → v3：诊断与改动

| 问题（v2 实测/审计） | v3 改动 |
| - | - |
| `table_parse` 只认 `re` 矩形算子；对标准 `x y m x y l S` 画出的表格线返回 `n_tables=0`（示例 PDF 4×3 网格实测为 0 表） | 重写为统一 tokenize：`m/l/h` 路径段 + `re` 四边都还原为线段，共线聚类+区间合并成横/竖线，竖线连通成网格组；`x_lines/y_lines/rows/cols` 独立复算 |
| 表格输出只是「网格骨架」，单元格为空、不关联页码、`--pages-dir` 形参未用、`tables.md` 全空行 | 逐页 `/Type/Page`→`/Contents` 取内容流带 `page`；按 `(x,y)` 用 bisect 把文本线落格，输出真实 `cells` 二维文本 + 表题注配对 + 非空 Markdown；`--result` 把网格并入 `result.result.tables[].grid` |
| `verify_check` 仅 A–F 6 项粗检，`hf_removed` 恒 PASS、`captions` 仅 WARN、手写 argv、无 `analyze()`、无 ablate、无 `self_check/gates/unbacked_numbers` | 重写为 14 项（C1–C14）逐项独立复算 + `analyze(..., ablate)` 引擎 + `--ablate all` 消融；`--emit-into` 回写 `validator_verdict/self_check/gates/unbacked_numbers/changelog` |
| `gain_probe` 自带一份与 `verify_check` 不一致的 3 条规则，对照与污染反例形同摆设 | 改为 `from verify_check import analyze`：正常 14 项 vs 退化 3 项双跑 + 7 类污染反例（丢章节/pages=0/编造题注/页锚越界/单元格造假/有网格线却 0 表/不可解码未登记） |
| 页眉页脚只认正则行，跨页重复的期刊名/卷期行（y=760）留在正文，`hf_removed` 少算 | 新增跨页重复带判定（同文本在 ≥2 页的 y>730 或 y<70 带出现即剔除），示例 `hf_removed` 2 → 4，C8 独立复算核对 |
| `result.figures/tables` 回填时误把题注 dict 的键当值写入（`{"id":"text","page":"page"}`） | 修复为 `{id, caption, page}`；C5 校验条目必须带合法 page 与非空 id/caption |
| `build_skeleton` 只认 `contract.keys()`，契约是字段名 list 时不兼容；手写 argv；不写 marker | 改 argparse；兼容 dict/list/`fields|required_fields`/缺省回退；写 `ledger.json` + `skill_marker.json` |
| 契约键名非规范名时 `result` 留 null（C1 必 FAIL） | `pdf_structure` 增词根别名映射回填（outline→sections、bibliography→references、`*text*`→按页全文…），映射不了填 `unknown` + uncertainty，不编造 |
| 无文字层扫描件仍写 `status=success` | 全文档 0 字符 → `failed_with_cause` + `uncertainty.no_text_layer` + `paragraphs=[]`，C12 核对 |
| `status_reason` 停留在 skeleton 文案、`evidence.coverage` 为空 | pdf_structure 回填完成后更新 `status_reason` 与 `evidence.coverage`（pages/chars/hf/two_col/undecodable） |
| 缺 `SUBMISSION.md`、examples 为空目录、无自测表 | 补 `SUBMISSION.md`（好任务/好作品/好效果）、`examples/`（case + 实跑 result + README）、本机全链实测表（见下） |

## 目录

```
submission/
├── SKILL.md                 # 技能本体（协议 + 五步流程 + 14 项校验清单 + 异常表）
├── SUBMISSION.md            # 好任务 / 好作品 / 好效果
├── README.md                # 本文件（v3 说明与自测）
├── resources/
│   ├── parsing-rules.md     # 页眉页脚带、双栏、跨页合并、题注配对、表格网格 9 条规则
│   └── result-template.json # result.json 骨架模板
├── examples/
│   ├── example-case.json    # 合成输入 case（case_id=demo-pdfparse-001）
│   ├── example-result.json  # v3 全链在合成 2 页 PDF 上实跑的结果（PASS）
│   └── README.md            # 示例版面与预期实测
├── scripts/
│   ├── build_skeleton.py    # Step0 落骨架 + 契约台账
│   ├── pdf_extract.py       # Step1 文本层 + 页坐标 + ToUnicode
│   ├── pdf_structure.py     # Step2 结构 + 双栏 + 跨页页眉页脚 + 契约回填（含别名）
│   ├── table_parse.py       # Step3 re/m/l 矢量线网格 + 单元格归属 + tables.md
│   ├── verify_check.py      # Step4 14 项独立复算 + analyze/ablate + 回写
│   └── gain_probe.py        # Step5 正常/退化双跑 + 7 类污染反例
├── worklog.md               # 重做记录
└── GITHUB_URL.txt
```

## 依赖与运行

零第三方依赖，仅 Python 3 标准库。Harbor 契约 64 请求 / 900 秒 / 16384 tokens；确定性脚本 0 请求。

```bash
# Step0 落骨架
python3 scripts/build_skeleton.py --case /input/case.json --input-root /input \
  --out /app/output/result.json --work-dir /app/work
# Step1 文本层提取（含 ToUnicode + 页坐标）
python3 scripts/pdf_extract.py --input-root /input --out-dir /app/work/pages
# Step2 结构解析并回填 result.json（含契约别名）
python3 scripts/pdf_structure.py --pages-dir /app/work/pages --out-dir /app/output --case /input/case.json
# Step3 表格网格（re 矩形 / m/l 线段两路；可并入 result）
python3 scripts/table_parse.py --pdf <pdf> --pages-dir /app/work/pages --out-dir /app/output \
  --result /app/output/result.json
# Step4 自检（14 项，回写 validator_verdict/self_check/gates/unbacked_numbers）
python3 scripts/verify_check.py --result /app/output/result.json --case /input/case.json \
  --pages-dir /app/work/pages --out-dir /app/output --emit-into
# Step5 增益证据（可选）
python3 scripts/gain_probe.py --result /app/output/result.json --out-dir /app/output \
  --pages-dir /app/work/pages --case /input/case.json --work-dir /app/work --emit-into
```

## 本机实测（v3，合成 2 页文本层 PDF）

| 编号 | 自测 | 结果 |
|---|---|---|
| S1 | build_skeleton 落骨架 | contract_fields=6，pdfs_found=1，ledger+marker 已写 |
| S2 | pdf_extract | pages=2 chars=1108 note=ok |
| S3 | pdf_structure | pages=2 headings=6 figs=2 tables=1 refs=2 **hf_removed=4** two_col=1 undecodable=0；status=success + status_reason |
| S4 | table_parse（`m/l` 4×3 网格） | **n_tables=1 filled_cells=12 merged_result=1**；cells=[[Sample,Coating,sigma (mS/cm)],[S1,None,1.2],[S2,LiNbO3,2.8],[S3,Al2O3,2.1]]；tables.md 非空 |
| S5 | verify_check | **PASS，14/14 applied，gates 全 true，unbacked=0** |
| S6 | gain_probe | normal PASS(14) / degraded PASS(3)，delta_checks=11；污染反例 **7/7 抓到、7/7 退化漏检** |
| S7 | 契约别名（list 契约 + paper_title/outline/bibliography/full_text/table_list） | C1 PASS；outline←sections、bibliography←references、full_text←按页全文、table_list←tables；paper_title→unknown + uncertainty |
| S8 | 无文字层扫描件（空内容流 1 页） | status=failed_with_cause + uncertainty.no_text_layer + paragraphs=[]；verify PASS（C4 跳过，13 项 applied） |
| S9 | 产物体量 | 示例 result.json ≈10.4KB（远低于 100KB 运维约束） |

## 限制与失败处理

- 只解析文本层 PDF（FlateDecode/LZW/ASCII85）；扫描图标注 `no_text_layer`、不 OCR。
- 表格只重建有矢量网格线的表（`re` 或 `m/l/h`）；无竖线三线表、合并单元格、跨页续表为最佳努力，不虚构。
- 公式为行级保真（原文 + 页码），不做 LaTeX 结构还原。
- 失败也交付：所有脚本退出码恒 0；加密 PDF 如实报 `failed_with_cause`。
- 增益证据是校验层正常/退化对照，非平台「基础 Agent vs 参赛 Skill」白板对照。

## 复用

换场景只需调整 `pdf_structure.py` 顶部的 `HEADING_RE / CN_HEADING_RE` 标题模式、`table_parse.py` 的 `TABCAP_RE` 表题注模式；管线与校验不变。
