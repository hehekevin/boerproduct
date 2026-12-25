# 科研知识库问答报告（demo-kb-qa-001）

## 1. 知识库盘点
- 输入文档 9 份：可检索 8 份、不可读/无文本层 1 份；段落单元 33 个（平均 17.4 词/单元）。所有输入文件只读、未改动。
- 类型分布：journal-article 2 份、preprint 2 份、conference-paper 1 份、dataset 1 份、other 1 份、supplement 1 份、thesis 1 份。
- 版本组 7 个（共 9 份文档）：同作品的重复件与旧版在检索中合并到保留件，不删除任何文件。
统计：文档 9 份｜可检索 8 份｜段落单元 33 个｜请求 12 条（已回答 9、证据不足 2、证据冲突 1）｜引文 12 条

## 2. 检索范围与方法
- 切分：先按空行切段落，超过 700 字符的段落按句切分为多个单元；单元带 doc_id / 段落号 / 行号 / 字符区间，可回链原文。
- 检索：BM25(k1=1.4,b=0.6)+title/alias/tag bonus; group dedupe keep-first; zh-bigram+en-word；只保留实词（英文小写词含去复数、中文 bigram 去停用字）；题名/别名/关键词/标签命中加权 0.35×idf。
- 判定：最佳单元覆盖查询实词权重 ≥ 0.55 才作答（列表题按文档覆盖 ≥ 0.60；第 2 条起的佐证/对照须 ≥ 0.50）；否则判证据不足并写明缺什么。
- 版本：同版本组只取一个最高分单元作答，keep 优先；引用非 keep 版本时降置信并注明保留件；同组其他版本列入“同作品其他版本”。
- 知识库索引指纹：2739a579236bc0c3（kb.json 与 kb_index.json 同源）。

## 3. 逐题问答

### Q01 Which documents study attention models for protein structure prediction?
- 状态：answered｜类型：list｜置信：high｜不确定性：none
- 回答：
  > 共检索到 3 份匹配文档（同作品的重复件与历史版本已合并到保留件，并在“同作品其他版本”列出）：
  > 1. 《Attention Networks for Protein Structure Prediction》（D01，2022，journal-article，published）— 依据：“The curated training set of the attention models contains 12,000 protein structures collected from the Protein Data Bank.”（第 3 段，行 12–12）
  > 2. 《Graph Attention Networks for Protein Folding》（D07，2024，conference-paper，conference）— 依据：“The graph attention model is trained on 20,000 protein structures and reuses the public training set of the attention models.”（第 3 段，行 10–10）
  > 3. 《Benchmark dataset for protein contact maps》（D04，2022，dataset，dataset）— 依据：“This dataset contains protein contact maps for benchmarking structure prediction models.”（第 2 段，行 8–8）
- 证据（逐字引文 + 定位）：
  - [C001] D01《Attention Networks for Protein Structure Prediction》（published，keep）第 3 段，行 12–12，char 424–545：“The curated training set of the attention models contains 12,000 protein structures collected from the Protein Data Bank.”
  - [C002] D07《Graph Attention Networks for Protein Folding》（conference，keep）第 3 段，行 10–10，char 340–465：“The graph attention model is trained on 20,000 protein structures and reuses the public training set of the attention models.”
  - [C003] D04《Benchmark dataset for protein contact maps》（dataset，keep）第 2 段，行 8–8，char 171–259：“This dataset contains protein contact maps for benchmarking structure prediction models.”
- 注记：同作品其他版本（不单独作为主引文）：D02(exact_duplicate,published)、D03(superseded_version,v1 preprint)

### Q02 What mean TM-score does the published attention model achieve on the CASP14 benchmark?
- 状态：answered｜类型：factoid｜置信：high｜不确定性：none
- 回答：
  > 依据 D01（Attention Networks for Protein Structure Prediction，published，第 4 段，行 14–14）：“On the CASP14 benchmark the model achieves a mean TM-score of 0.72 and improves over the best prior baseline by 0.08.”
- 证据（逐字引文 + 定位）：
  - [C004] D01《Attention Networks for Protein Structure Prediction》（published，keep）第 4 段，行 14–14，char 547–664：“On the CASP14 benchmark the model achieves a mean TM-score of 0.72 and improves over the best prior baseline by 0.08.”
- 注记：同作品其他版本（不单独作为主引文）：D02(exact_duplicate,published)、D03(superseded_version,v1 preprint)

### Q03 How many protein structures are in the training set of the attention models?
- 状态：conflict｜类型：numeric｜置信：medium｜不确定性：medium
- 回答：
  > 资料中对同一问题给出的数值不一致，已并列保留各来源原文，未做取舍：
  > - C005（D07，conference，第 3 段，行 10–10）：“The graph attention model is trained on 20,000 protein structures and reuses the public training set of the attention models.”
  > - C006（D01，published，第 3 段，行 12–12）：“The curated training set of the attention models contains 12,000 protein structures collected from the Protein Data Bank.”
- 证据（逐字引文 + 定位）：
  - [C005] D07《Graph Attention Networks for Protein Folding》（conference，keep）第 3 段，行 10–10，char 340–465：“The graph attention model is trained on 20,000 protein structures and reuses the public training set of the attention models.”
  - [C006] D01《Attention Networks for Protein Structure Prediction》（published，keep）第 3 段，行 12–12，char 424–545：“The curated training set of the attention models contains 12,000 protein structures collected from the Protein Data Bank.”
- 注记：同作品其他版本（不单独作为主引文）：D02(exact_duplicate,published)、D03(superseded_version,v1 preprint)
- 缺口［conflict］：不同来源对同一数量给出不同数值：C005(D07)=20,000；C006(D01)=12,000

### Q04 李雷的学位论文中低剂量CT噪声抑制方法把峰值信噪比提高了多少？
- 状态：answered｜类型：numeric｜置信：medium｜不确定性：low
- 回答：
  > 依据 D09（基于自监督学习的低剂量CT噪声抑制研究，camera-ready，第 3 段，行 15–15）：“在低剂量 CT 数据集上，该方法将峰值信噪比提高 2.1 dB，结构相似性达到 0.93。”
- 证据（逐字引文 + 定位）：
  - [C007] D09《基于自监督学习的低剂量CT噪声抑制研究》（camera-ready，keep）第 3 段，行 15–15，char 164–209：“在低剂量 CT 数据集上，该方法将峰值信噪比提高 2.1 dB，结构相似性达到 0.93。”

### Q05 How much does the self-supervised CT denoising model improve PSNR over the supervised baseline?
- 状态：answered｜类型：numeric｜置信：high｜不确定性：none
- 回答：
  > 依据 D08（Low-dose CT denoising with self-supervised learning，preprint，第 3 段，行 12–12）：“On the AAPM-Mayo clinic low-dose CT dataset, the self-supervised model improves PSNR by 1.6 dB over the supervised baseline.”
- 证据（逐字引文 + 定位）：
  - [C008] D08《Low-dose CT denoising with self-supervised learning》（preprint，keep）第 3 段，行 12–12，char 353–477：“On the AAPM-Mayo clinic low-dose CT dataset, the self-supervised model improves PSNR by 1.6 dB over the supervised baseline.”

### Q06 Does the self-supervised CT denoising model need clean targets?
- 状态：answered｜类型：yesno｜置信：medium｜不确定性：low
- 回答：
  > 依据 D08（Low-dose CT denoising with self-supervised learning，preprint，第 2 段，行 10–10）：“Abstract: We study self-supervised denoising for low-dose CT imaging without clean targets.”
  > （以上为原文表述，未超出原文作推断；直接判定请核对所引段落上下文。）
- 证据（逐字引文 + 定位）：
  - [C009] D08《Low-dose CT denoising with self-supervised learning》（preprint，keep）第 2 段，行 10–10，char 260–351：“Abstract: We study self-supervised denoising for low-dose CT imaging without clean targets.”

### Q07 Compare the attention models for protein structure prediction and protein folding.
- 状态：answered｜类型：compare｜置信：medium｜不确定性：low
- 回答：
  > 依据 D07（Graph Attention Networks for Protein Folding，conference，第 3 段，行 10–10）：“The graph attention model is trained on 20,000 protein structures and reuses the public training set of the attention models.”
  > 另见 D01（Attention Networks for Protein Structure Prediction，published，第 3 段，行 12–12）：“The curated training set of the attention models contains 12,000 protein structures collected from the Protein Data Bank.”
- 证据（逐字引文 + 定位）：
  - [C010] D07《Graph Attention Networks for Protein Folding》（conference，keep）第 3 段，行 10–10，char 340–465：“The graph attention model is trained on 20,000 protein structures and reuses the public training set of the attention models.”
  - [C011] D01《Attention Networks for Protein Structure Prediction》（published，keep）第 3 段，行 12–12，char 424–545：“The curated training set of the attention models contains 12,000 protein structures collected from the Protein Data Bank.”
- 注记：同作品其他版本（不单独作为主引文）：D02(exact_duplicate,published)、D03(superseded_version,v1 preprint)

### Q08 What is the sample size of the randomized clinical trial for the proposed drug?
- 状态：insufficient_evidence｜类型：factoid｜置信：low｜不确定性：high
- 回答：
  > 知识库中没有足以回答该问题的依据，不敢给出结论。问题中的关键词 sample、size、randomized、clinical、trial、proposed、drug 在所有可检索段落中均未出现。已检查 8 个可检索文档、33 个段落单元（不可读 1 份）。
- 缺口［no_evidence］：无段落达到覆盖阈值（wcov>=0.55）

### Q09 扫描件里报告了哪些实验结果？
- 状态：insufficient_evidence｜类型：factoid｜置信：low｜不确定性：high
- 回答：
  > 知识库中没有足以回答该问题的依据，不敢给出结论。问题中的关键词 扫描、描件、实验、验结、结果 在所有可检索段落中均未出现。已检查 8 个可检索文档、33 个段落单元（不可读 1 份）。
- 缺口［no_evidence］：无段落达到覆盖阈值（wcov>=0.55）
- 缺口［unreadable_source］：文件 D06（empty，empty）在题名/文件名层面命中 扫描、描件，但无可用文本层或文件为空（text_status=empty, format=empty），无法从中取证

### Q10 重建知识库索引并确认文档、段落单元与版本组统计一致
- 状态：answered｜类型：index｜置信：high｜不确定性：none
- 回答：
  > 知识库索引已重建并通过一致性复核：输入文档 9 份（可检索 8 份、不可读/无文本层 1 份），段落单元 33 个，版本组 7 个（keep 7、exact_duplicate 1、superseded_version 1），索引指纹 2739a579236bc0c3。输入文件未改动。
- 注记：index 请求：由 kb.json / versions.json 实时统计生成

### Q11 确认本次操作是否修改了输入文件，并给出只读与恢复说明
- 状态：answered｜类型：recovery｜置信：high｜不确定性：none
- 回答：
  > 本技能对 /input 只读：不移动、不删除、不覆盖任何输入文件，因此不存在需要回滚的写操作；原始文件保持原状（清单中 9 份文件均已记录 sha256 供核对）。重复件与旧版通过版本组标注并在检索中以 keep 版本为主引用，而非删除。不可读/无文本层文件 D06 已在 failures.unreadable 登记，检索时跳过并由 gaps 显式提示。
- 注记：recovery 请求：由 kb.json / versions.json 实时统计生成

### Q12 Which documents discuss protein folding?
- 状态：answered｜类型：list｜置信：high｜不确定性：none
- 回答：
  > 共检索到 1 份匹配文档（同作品的重复件与历史版本已合并到保留件，并在“同作品其他版本”列出）：
  > 1. 《Graph Attention Networks for Protein Folding》（D07，2024，conference-paper，conference）— 依据：“Graph attention networks are used for protein folding and residue contact prediction.”（第 2 段，行 8–8）
- 证据（逐字引文 + 定位）：
  - [C012] D07《Graph Attention Networks for Protein Folding》（conference，keep）第 2 段，行 8–8，char 253–338：“Graph attention networks are used for protein folding and residue contact prediction.”

## 4. 版本与重复文件处置
- G01（依据 sha256+doi+title-author-year，置信 high）：保留 D01；D01=published(keep)；D02=published(exact_duplicate)；D03=v1 preprint(superseded_version)
- G02（依据 single，置信 high）：保留 D04；D04=dataset(keep)
- G03（依据 single，置信 high）：保留 D05；D05=supplement(keep)
- G04（依据 single，置信 high）：保留 D06；D06=unknown(keep)
- G05（依据 single，置信 high）：保留 D07；D07=conference(keep)
- G06（依据 single，置信 high）：保留 D08；D08=preprint(keep)
- G07（依据 single，置信 high）：保留 D09；D09=camera-ready(keep)

## 5. 不可读、失败与不确定性
- 不可检索：D06（empty，empty）— 无可用文本层或文件为空（text_status=empty, format=empty）
- Q03 未给出肯定回答（conflict，不确定性 medium）：资料中对同一问题给出的数值不一致，已并列保留各来源原文，未做取舍： - C005（D07，conference，第 3 段，行 10–10）：“The graph attention model is trained on 20,000 protein structures and reuses the public…
- Q08 未给出肯定回答（insufficient_evidence，不确定性 high）：知识库中没有足以回答该问题的依据，不敢给出结论。问题中的关键词 sample、size、randomized、clinical、trial、proposed、drug 在所有可检索段落中均未出现。已检查 8 个可检索文档、33 个段落单元（不可读 1 份）。
- Q09 未给出肯定回答（insufficient_evidence，不确定性 high）：知识库中没有足以回答该问题的依据，不敢给出结论。问题中的关键词 扫描、描件、实验、验结、结果 在所有可检索段落中均未出现。已检查 8 个可检索文档、33 个段落单元（不可读 1 份）。

## 6. 复现
- 命令顺序：scan.py → classify.py → versions.py → qa.py → verify.py（参数见 SKILL.md）；输入只读，输出写 /app/output 与 /app/work。
- 机检：verify.py 独立复核引文逐字性、定位区间、来源 sha256、版本处置、请求覆盖、弃答诚实性、索引一致性与报告数字；结论见 verify.json。
