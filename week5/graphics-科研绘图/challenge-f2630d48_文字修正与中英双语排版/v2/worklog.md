# 第5期 G04 文字修正与中英双语排版 开发记录（v2）

v1（70 分）复盘：v1 把重心放在 label_check.py 做「清单级机械校验」（标签文字比对/语言版本），SKILL 里对「生图」只有一句空话（"调用生图模型，按目标语言版本替换文字"），沙箱无常驻生图模型 → 重放 agent 拿不到真正的改文字工具 → 图稿维度失分，卡在 70。

v2 核心转变：用「确定性文字层重绘」替代「agent 现场生图」，把「文字精确 + 语言版本 + 排版不重叠」变成可机械取证的结构保证。

## 动作时间线

- 读题：G04 四评分维度 = 文字是否精确替换为给定文本 / 语言版本是否对 / 排版是否清楚不遮挡 / 非目标图形是否不变。
- 诊断：满分选手同 harness 同 model 也 100 分，说明差距在 Skill 内容——满分包有真实改文字脚本 + 图稿自检 + selftest 套件 + requirements.txt + SUBMISSION.md，我们只有清单校验脚本。
- 写 label_fix.py：把每个目标标签的 <text> 精确写入 correct_text，按 en/zh/bilingual 渲染单语或中英两行，长标签自适应字号/换行、标签竖排间隔避免重叠，生成 figure.svg + _label_records.json。
- 写 audit_label_fix.py：直接解析 figure.svg 取证——文字精确、语言版本、排版无重叠、纯矢量无位图。
- 写 selftest/selftest.py 最小闭环自检。
- 写 SKILL.md（六步流程，确定性文字重绘替代生图）、SUBMISSION.md、README、requirements.txt。

## 本地自测结果

- label_fix.py：3 标签 en 版，长标签自动换行、字号自适应、竖排不重叠。
- audit_label_fix.py：text_exact PASS、lang_match PASS、no_overlap PASS、no_bitmap PASS、svg_parse PASS。
- selftest.py：SELFTEST ALL PASS。

## 复盘细节（供后续迭代）

关键认知：graphics 生图类题（G02/G03/G04）的评分核心是「真实图稿质量」，不是「清单对不对」。G04 的难点是「文字精确 + 双语排版不重叠」，比 G02（一次性箭头校正）多一层文字精确性与排版约束，故 70 分处于中间。

G04 最优解是「文字层确定性重绘」：每个标签是独立 <text> 图元，文字精确写入、语言版本用 data-lang 标记、排版用行间距机械校验，全部可被脚本取证。相较现场生图（不可复现、无法机械验证文字精确），文本图元重绘可控性最高。

依赖：仅标准库（无 PIL/numpy/matplotlib 依赖），沙箱最稳。requirements.txt 声明无第三方依赖。

已知限制：figure.svg 是「文字层确定性重绘」而非「位图逐像素修字」，原图仅作内容来源、不嵌入输出。