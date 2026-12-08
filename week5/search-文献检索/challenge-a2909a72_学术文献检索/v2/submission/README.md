# lit-search-r2 — 学术文献检索 Skill（脚本先行增强版）

面向"围绕科研问题检索并筛选学术文献"，产出**可追溯候选集 + 排序/筛选依据 + 遗漏说明**。

核心增强：新增确定性引擎 `search_engine.py`，把「真实响应的书目抽取 / 三级去重 / 关键词扩展 / rubric 稳定排序 / 冻结参考集覆盖度」五项机械动作下沉为脚本（恒 0 模型请求），模型预算只留给相关性裁决与纳排理由；并补 `verify_check.py`（真实性/追溯/覆盖度分母诚实校验）+ `gain_probe.py`（增益双跑，用真跑出的 delta 证明机检价值）。

## 文件清单

| 文件 | 作用 |
|------|------|
| `SKILL.md` | Skill 本体：强制执行协议 + 线性六步 + 输出 schema + 校验器抓错清单 + 异常处置 |
| `scripts/search_engine.py` | 确定性引擎：`--extract-records` / `--dedupe` / `--expand-keywords` / `--rank` / `--coverage`（0 模型请求） |
| `scripts/build_skeleton.py` | 输入盘点 + 落 result.json 骨架 + 预抽书目 |
| `scripts/verify_check.py` | 结构/真实性/追溯/覆盖度分母诚实 校验器 |
| `scripts/gain_probe.py` | 增益对照双跑 + 五类污染反例自测 + 三级去重演示，写 result.gain_evidence |
| `resources/example-materials.json` | 合成材料（Crossref/EuropePMC/OpenAlex 响应 + BibTeX）示例 |
| `resources/example-records.json` | 合成书目记录（含跨库重复）示例 |
| `resources/example-terms.json` | 中英术语对齐表示例 |
| `resources/example-scored.json` | rubric 打分示例 |
| `resources/example-refs.json` / `example-hits.json` | 冻结参考集 + 命中日志示例 |
| `resources/example-result.json` | 示意输出（**非正式答案**，仅说明接口） |
| `worklog.md` | 重设计动作记录 |

## 快速使用（他人复用）

1. 把 Skill 安装到 `/skills/weekly-skill`（脚本路径相应调整）。
2. Agent 按 SKILL.md 六步流程执行：抄契约落骨架 → 明确问题/范围 → 脚本抽取+去重 →
   关键词扩展+裁判排序 → 覆盖度核验 → 校验收尾。每步之后 result.json 始终存在且可解析。
3. 机械活（书目抽取/去重/关键词展开/排序/覆盖度）全部走 search_engine.py，不手工手写。

## 本地自测

```bash
cd submission
# ① 引擎五子命令自检（用合成示例）
python3 scripts/search_engine.py --extract-records resources/example-materials.json
python3 scripts/search_engine.py --dedupe resources/example-records.json
python3 scripts/search_engine.py --expand-keywords resources/example-terms.json
python3 scripts/search_engine.py --rank resources/example-scored.json
python3 scripts/search_engine.py --coverage resources/example-refs.json resources/example-hits.json

# ② 结构校验 + 增益双跑
python3 scripts/verify_check.py --result resources/example-result.json --out /tmp/check_report.json
python3 scripts/gain_probe.py --result resources/example-result.json
# 预期：verify_check PASS；gain_probe caught_pollution=5 total_pollution=5
```

## 边界说明

- 本 Skill 的 gain_probe 是「Skill 校验层两模式对照」，用于证明机检（去重+校验）相对裸模型输出的增益；**不等于**平台「基础 Agent vs 参赛 Skill」白板对照，平台对照由平台生成。
- 覆盖度分母必须来自冻结的参考集，绝不从结果集反推；参考集缺失时 coverage=null 并如实声明。
- 只从材料抽真实文献，不编造材料外文献；相关性与纳排理由由模型裁决（语义判断，存在误判风险）。