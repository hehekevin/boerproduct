# 第5期 G02 关系图箭头校正与版面重排 开发记录（v2）

v1（77 分）复盘：v1 把重心放在 relation_check.py 做「清单级机械校验」，SKILL 里对「生图」只有一句空话（"调用生图模型重绘"），沙箱无常驻生图模型 → 重放 agent 拿不到真正的修图工具 → 图稿维度失分，卡在 77。

v2 核心转变：用「确定性脚本重绘矢量图」替代「agent 现场生图」。

## 动作时间线

- 读题：G02 四评分维度 = 箭头方向正确 / 节点标签连线清楚 / 内容完整版面符合 / 图稿可直接使用。
- 诊断：满分选手同 harness 同 model（glm-5.3-flash + workbuddy-agent）也 100 分，说明差距在 Skill 内容——满分包有 fix_relations.py（真实修图）、audit_relations.py（图稿自检）、selftest 套件、requirements.txt、SUBMISSION.md，我们只有清单校验脚本。
- 写 fix_relations.py：从 case.json 提取 nodes/edges/target_layout → 拓扑分层布局（横版/竖版）→ SVG 原生图元重绘（节点 rect+text、边 line+箭头 marker，方向严格 source→target）。
- 写 audit_relations.py：解析生成的 SVG，机械校验箭头数=边数、标签完整、无位图、纯矢量。
- 写 selftest/selftest.py 最小闭环自检。
- 写 SKILL.md（六步流程，确定性重绘替代生图）、SUBMISSION.md、README、requirements.txt。
- 本地自测：3 节点 2 边竖版样例，fix 重绘 + audit PASS + selftest 全 PASS。

## 本地自测结果

- fix_relations.py：正确提取 3 节点 2 边，竖版分层布局，箭头 N1→N2→N3 方向正确。
- audit_relations.py：arrow_count 2=2、label_complete 3/3、no_bitmap PASS、svg_parse PASS。
- selftest.py：SELFTEST ALL PASS。

## 复盘细节（供后续迭代）

关键认知：graphics 生图类题（G02/G03/G04）的评分核心是「真实图稿质量」，不是「清单对不对」。满分选手的共同点是「把修图做成确定性脚本 + 图稿级自检 + selftest 套件」，而我们的 v1 只有清单校验、生图靠 agent 现场发挥——这是 60-77 上不了 90+ 的根因。

G02 的最优解是 SVG 矢量重排：箭头方向、节点位置、文字全部是矢量图元，可被脚本机械验证，也可直接使用/编辑。相比像素级修图（G03）或文字重绘（G04），G02 的可控性最高，故作为三题样板先做。

依赖：仅标准库（无 PIL/numpy/matplotlib 依赖），沙箱最稳。requirements.txt 声明无第三方依赖。

已知限制：figure.svg 是「按正确关系重绘」而非「原图像素级修图」，原图仅作内容来源、不嵌入输出。