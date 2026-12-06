# 第5期 G03 局部修改与连续版本保护 开发记录（v2）

v1（62 分）复盘：v1 把重心放在 version_guard.py 做「清单级机械校验」（底图衔接/对象命中/保护范围），SKILL 里对「生图」只有一句空话（"调用生图模型做局部修改"），沙箱无常驻生图模型 → 重放 agent 拿不到真正的修图工具 → 图稿维度失分，卡在 62（三题差距最大）。

v2 核心转变：用「确定性对象重绘」替代「agent 现场生图」，把「只改指定 + 保护其余 + 版本延续」变成可机械取证的结构保证。

## 动作时间线

- 读题：G03 四评分维度 = 局部修改是否只改指定对象 / 连续多轮是否正确衔接 / 保护范围是否守恒 / 交付修改记录是否完整可核对。
- 诊断：满分选手同 harness 同 model（glm-5.3-flash + workbuddy-agent）也 100 分，说明差距在 Skill 内容——满分包有真实修图脚本 + 图稿自检 + selftest 套件 + requirements.txt + SUBMISSION.md，我们只有清单校验脚本。
- 写 local_edit.py：把整图建模为命名对象图元组（<g data-label>），从 case.json 提取多轮工单，逐轮只替换 target_object 颜色/形状、其余逐组保留，生成 figure_r1..rN.svg + _edit_records.json。
- 写 audit_local_edit.py：直接解析每版 SVG 取证——protected 图元逐轮守恒、target 每轮必变、base_version 衔接、纯矢量无位图。
- 写 selftest/selftest.py 最小闭环自检。
- 写 SKILL.md（六步流程，确定性对象重绘替代生图）、SUBMISSION.md、README、requirements.txt。

## 本地自测结果

- local_edit.py：3 对象 2 轮，第1轮改细胞A红、第2轮基于v1改蛋白C三角+蓝，保护区守恒。
- audit_local_edit.py：protection_kept PASS、target_changed PASS、version_chain PASS、no_bitmap PASS、svg_parse PASS。
- selftest.py：SELFTEST ALL PASS。

## 复盘细节（供后续迭代）

关键认知：graphics 生图类题（G02/G03/G04）的评分核心是「真实图稿质量」，不是「清单对不对」。G03 额外难点是「局部 + 连续版本」，即必须证明每轮「只动了该动的、没动不该动的」且「前几轮修改不丢」，这比 G02（一次性箭头校正）更难，故 62 分差距最大。

G03 最优解是「对象图元重绘」：把整图结构化拆成命名对象组，每轮只替换目标组图元、其余组逐位复制，保护守恒与版本延续天然成立，且能被脚本逐图元比对取证。相较位图逐像素抠图（依赖 PIL 且难证明"只改局部"），矢量对象重绘可控性最高。

依赖：仅标准库（无 PIL/numpy/matplotlib 依赖），沙箱最稳。requirements.txt 声明无第三方依赖。

已知限制：figure_rN.svg 是「按对象清单确定性重绘」而非「位图逐像素抠图」，原图仅作内容来源、不嵌入输出。