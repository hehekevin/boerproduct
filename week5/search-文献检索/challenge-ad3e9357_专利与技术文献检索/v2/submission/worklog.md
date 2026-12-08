# worklog — patent-search-verify（challenge-ad3e9357）v2

## 2026-12-08 v2 开发记录（第 5 期优化）

### 诊断依据
- 第 5 期窗口内本站最好成绩 attempt 141371 = **64.67 分**（12-04），此前 v1 为 61.33（11-19）。
- 榜首「波尔用户小丸子」81 分，gap ≈ 16.3 分，属可优化区间（used=1，剩 4 次额度）。
- 题面 special 明确：真实材料为「6 条专利记录 + 3 个 USPTO 传真 PDF + 对比论文，官方法律状态
  未知，observed links 非穷尽族/等权利范围，WO 归并保留 OCR 边界」；task.md 要求「PDF parsing
  receives the actual PDF（无预提取答案层）」。

### v1 失分根因（对号）
1. **机制未落地**：v1 README 宣称 5 脚本（含 gain_probe/schema_guard）+ 双跑 + 污染反例，
   但实际只打包 3 脚本（build_skeleton/norm_family/verify_check）。题面反复强调"文字自述不能
   替代实际运行证据"——增益可验证性(5)+创新证据(5)无实据。
2. **无 PDF 解析**：真题含 3 个 USPTO 传真 PDF，v1/v2 前版对 PDF 一律跳过，号码定位与 claim
   逐字回证丢失（结果正确性 15 + 可核验性 5 的核心）。
3. **主题检索对中文 0 命中**：extract_topic 只认英文单词正则，中文 question 提取不到关键词。
4. **排序语义缺陷**：机器复算顺序不含 label，exclude 镜像条目(direct)会挤占 keep 顺序。

### v2 改动
| 文件 | 改动 |
|------|------|
| scripts/verify_check.py | 抽出 analyze() 纯函数；回证池扩到 case.json + 输入材料 + PDF 提取层；排序纳入 label 层级；四键自检 self_check/gates/unbacked_numbers/validator_verdict |
| scripts/gain_probe.py | 新增：正常 vs 退化(--ablate)双跑 + 4 类领域污染反例自测，写 result.gain_evidence |
| scripts/extract_pdf.py | 新增：纯标准库 PDF 文本层提取（FlateDecode + TJ/Tj + 十六进制串），扫描图如实标注 no_text_layer |
| scripts/topic_search.py | 补中文关键词提取（4/3/2 字 n-gram + 停用字过滤）；读骨架 item._text 正文 |
| scripts/build_skeleton.py | 候选条目保留正文 _text；items 增加 evidence[数组] 字段 |
| scripts/norm_family.py | 排序规则统一 label 层级 → relevance → confidence → item_id |
| SKILL.md | 六步流程纳入 PDF 提取 + 增益双跑；schema 补 gain_evidence |
| README.md | 重写，含真实实测对照数字与 v1→v2 差异 |

### 本地实测（Python 3.13，Windows，合成案例 demo-patent-001）
- 全链路 5 脚本退出码全 0。
- verify_check 终态（Agent 判定后的 example-result.json）verdict=PASS，problems=[]，7 项检查全 applied。
- gain_probe 双跑：正常模式 7 检查项 / 退化模式 1 检查项（delta=+6）。
- 污染反例自测：注入 4 类污染（篡改 norm_number 为 XX9999999999、幽灵族 F-FAKE、清空 keep 专利
  legal_status、清空 claims），正常模式 4 项全抓到（FAIL），退化模式全漏（PASS），
  caught_by_normal_mode=true。
- PDF 提取：构造文本层 PDF（FlateDecode + Tj），extract_pdf 正确提取号码与 claim 句，
  回证池可命中 US20200123456A1 与 coating layer 句。

### 键归属（多脚本禁写同一键）
- build_skeleton.py：骨架全部初始键（含 items._text 正文）
- extract_pdf.py：不写 result.json，只写 /app/work/material_text/*.txt + materials_pdf.json
- topic_search.py：items[].criteria_hit、items[].tech_points、result.topic_match
- norm_family.py：items[].norm_number、items[].family_id、result.family_groups、result.screening
- gain_probe.py：result.gain_evidence、result.efficiency
- verify_check.py：顶层 self_check / gates / unbacked_numbers / validator_verdict

### 诚实边界
1. 增益对照是本校验层 normal vs degraded 两模式，**不等于**平台基础 Agent 白板对照；平台对照由平台生成。
2. 干净合成输入上（无违规）退化臂漏检数为 0（无违规可漏），增益证据主要来自污染反例副本，
   已在 gain_evidence.interpretation_rule 说明 delta=0 含义。
3. 族归并按 ledger 声明的族键机械归并，不是官方 INPADOC 口径。
4. 法律状态是登记快照转述，不是官方实时核验结论；示例 status 均为合成数据。
5. PDF 提取只解析文本层；若真题传真是扫描图（无文本层），本包如实标注、不 OCR（无 OCR 依赖可引），
   该情形登记进 uncertainties，不编造。
6. examples 全部合成（号码/著录项/摘录虚构），非正式答案。
7. GITHUB_URL.txt 需在公开仓库推送后生成，当前占位。

### 待办
- 推送 boerproduct 仓库 week5 v2 目录后，回写 GITHUB_URL.txt 指向 v2。
- 生成 trace 并校验后提交（used=1，剩 4 次）。