# Nanopublication 论断抽取与打包 Skill（nanopub-assertion-extractor）

从科研论文（正文/摘要/片段）抽取科学论断，把每条断言打包为标准 **四命名图 Nanopublication**（TriG：head / assertion / provenance / pubinfo），每条绑定逐字证据引文与精确来源定位，可被下游程序直接解析。

## 解决的四问

| 问题 | 本 Skill 的做法 |
|---|---|
| 拆得细 | 句子级 + 并列/因果/转折连接词二次切分，每条标注 kinds（numeric/comparison/causal/scoped）与 falsifiable |
| 对得上 | 中英扩展词重叠定位最小充分证据 excerpt，逐字 `evidence_quote` + `evidence_location`，无证据标 unsupported 不编造 |
| 追得回 | provenance 图含来源论文 + 证据引文 + 定位 + 强度 + hedging 标记，URI 可回到原文 |
| 读得懂 | 标准四命名图 TriG + 结构化 result.json + 断言-原文对照表，可机械校验 |

## 安装与依赖

- 无第三方依赖，仅 Python 3 标准库。
- 文件全部 UTF-8 文本；≤50 文件、单文件 ≤500KB、总量 ≤2MB。

## 运行流程（Harbor 契约）

输入 `/input/case.json` + `task.md` + 来源材料；输出 `/app/output/result.json`。

```bash
# 0 落骨架 + 输入盘点
python3 scripts/build_skeleton.py --case /input/case.json --input-root /input \
  --out /app/output/result.json --work-dir /app/work

# 1 断言拆分 + hedging 判定 + 证据绑定
python3 scripts/nano_extract.py --work /app/work --out /app/output/result.json

# 2 四命名图 TriG 导出 + 对照表
python3 scripts/nano_export.py --work /app/work --out-dir /app/output \
  --result /app/output/result.json

# 3 结构校验
python3 scripts/validate_np.py /app/output/nanopubs.trig

# 4 八项机械复核（判据看 validator_verdict）
python3 scripts/verify_check.py --result /app/output/result.json --work-dir /app/work --emit-into

# 5 增益证据（可选）
python3 scripts/gain_probe.py --result /app/output/result.json --work-dir /app/work --emit-into
```

## 最小调用示例（示意，非正式案例结果）

输入 `source.json`：

```json
{"conclusion": "Treatment with drug X significantly reduced tumor volume in mice (p = 0.01), and increased survival by 40%.",
 "paragraphs": [{"no": 2, "text": "Treatment with drug X significantly reduced tumor volume in mice (p = 0.01).", "page": "4"}]}
```

运行后 `assertions.json` 含两条独立断言（NP001 降低肿瘤、NP002 提高生存），各自带 `assertion_strength`（definitive）、`evidence_quote`、`evidence_location`；`nanopubs.trig` 含两个标准四图 nanopublication。

## 适用范围与限制

- 适用：有文本层的科研材料（PDF 文本层 / 纯文本 / Markdown / 内嵌文本）。
- 不适用：无文本层扫描件（需 OCR，本包不引入，如实标注 `no_text_layer`）。
- 不做密码学签名与 trusty URI；URI 为离线占位（未签名未注册）。
- 词重叠为启发式证据定位，最终以逐字 quote 回证为准。

## 文件清单

```
SKILL.md                         Skill 主说明（六步流程 + 输出 schema + 八项机检）
README.md                        本使用说明
scripts/build_skeleton.py        落骨架 + 输入盘点（source.json）
scripts/nano_extract.py          断言拆分 + hedging 闸门 + 证据绑定
scripts/nano_export.py           四命名图 TriG 导出 + 对照表
scripts/validate_np.py           TriG 结构校验
scripts/verify_check.py          八项机械复核
scripts/gain_probe.py            增益对照双跑 + 污染反例
references/*.md                  结构规范 / TriG 模板 / 抽取规范 / 自检 / 常见错误 / 示例
```