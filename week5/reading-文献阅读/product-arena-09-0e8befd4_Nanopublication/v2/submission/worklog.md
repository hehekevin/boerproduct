# worklog

- 读取 task.md 全文，确认四问（拆得细/对得上/追得回/读得懂）、评分维度（实际效果40/使用增益25/创新增益15/可靠体验10/生态贡献10）与 Harbor 运行契约（/input/case.json、/app/work、/app/output/result.json、预算64请求/900秒、≤50文件/单文件500KB/总量2MB）。
- 诊断 v1(69分) 失分根因：v1 只有 SKILL.md + references 文档 + validate_np.py（仅校验 TriG 结构/四图/括号/谓词），核心动作（拆断言、绑证据、定 hedging 强度、忠实性）全靠 LLM 现场照做，增益无法机械验证，validate_np 不校验评分最重的断言粒度/证据最小充分性/hedging 一致性。
- 对比 grok 文件（只读）：grok 有 nano_build.py 确定性脚本，但只输出三图 JSON-LD（缺 head 图、provenance 六要素），不是标准四命名图 TriG；词重叠匹配弱、硬编码 ZH_EN 词典、无 hedging 闸门、无忠实性校验、无增益闭环。
- 决策：保留我方 v1 标准四命名图 TriG 规范（正确性根基）+ 吸收 grok 确定性脚本思路 + 补最关键缺口（确定性拆分/hedging 闸门/证据最小充分性 + 增益双跑 + 八项机检闭环）。
- 创建 scripts/build_skeleton.py：输入盘点（case.json/source.json/material.json 归一为 source.json 段落池）+ 落 result.json 骨架（含 case_id + output_contract 全字段），退出码恒 0、失败也交付。
- 创建 scripts/nano_extract.py：句子级 + 并列/因果/转折连接词二次切分（保护小数点不被误切、剥离行首残留连接词）；每条标注 kinds（numeric/comparison/causal/scoped）与 falsifiable；hedging 闸门自动分级（definitive→suggestive→conditional→correlational 保守取低，兼容中英标记）；中英扩展词重叠定位最小证据 excerpt、标 support（supported/partial/unsupported）。
- 创建 scripts/nano_export.py：把 support != unsupported 的断言导出为标准四命名图 TriG（head/assertion/provenance/pubinfo）+ 断言-原文对照表；URI 用离线占位（https://w3id.org/np/LOCAL/…），不伪造 purl.org/np 签名 URI。
- 创建 scripts/verify_check.py：八项机械复核（契约字段/断言非空/复合句整段塞入/证据绑定/证据回证/hedging 一致性/trig 四图结构/unsupported 泄漏），判据写 validator_verdict，退出码恒 0。
- 创建 scripts/gain_probe.py：正常（六项机检全开）vs 退化（--ablate all）双跑 + 四类污染反例（丢证据/丢 case_id/hedge 漏判/空断言）自测，正常抓到退化漏检。
- 修复 validate_np.py：辅助图（npex:sourcePaper 题录图）不含四图片段时跳过四图校验，仅要求花括号配平，避免误报。
- 本地实测（合成样例）：4 断言全 supported、四图 nanopub 4/4 通过 validate、verify PASS、gain 污染 4/4 抓到；unsupported 反例正确进 uncertainties 且不生成 nanopub（不编造证据）。
- 收尾核对：SKILL.md 111 行（≤150）、6 脚本纯标准库、16 个 UTF-8 文本文件、总量 209KB，全部合规。

## 第5期适配
- GITHUB_URL 指向 week5/v2；归档 boerproduct week5/reading-文献阅读/product-arena-09-0e8befd4_Nanopublication/v2。