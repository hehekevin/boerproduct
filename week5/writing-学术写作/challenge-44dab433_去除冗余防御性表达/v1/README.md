# 去除稿件中的冗余防御性表达 Skill

删去多余退让，留下必要限定。清理讨论成稿中的无据疑虑、先设立再否认、空泛退让，保留事实/数据/阴性结果/真实限制/后续建议。

## 用途
对照研究记录和编辑要求，清理成稿中的冗余防御性表达，让发现更清楚，同时保住必要限定和授权范围。

## 输入
- /input/case.json + /input/materials/（研究记录、完整原稿、编辑要求）

## 输出
- result.text = 完整修订稿（主产物，也是最终响应正文）
- result.changes = 主要改动及材料依据
- result.json 含 case_id/result/evidence/status/uncertainties

## 核心纪律
- 删多余、留必要：不删非随机设计、阴性结果、明确限制。
- 对照材料，原稿合适处保持原样。
- 不按否定词数/删除字数计分，改动质量看是否保真。
- 不虚构证据、不删关键设计边界。

## 脚本
- scripts/clean_check.py：result.text 完整 + 统一字段 + 改动项有效性校验。

## 最小调用示例
```bash
python3 scripts/clean_check.py --result examples/example-result.json --case examples/example-case.json
```
examples/ 为合成示意（虚构），非正式答案。
