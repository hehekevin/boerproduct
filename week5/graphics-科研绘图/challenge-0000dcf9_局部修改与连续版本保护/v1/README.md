# 局部修改与连续版本保护 Skill（G03）

只修改科研插图中指定的对象，保护其余内容，连续多轮修改正确继承。

## 用途
指导 Agent 调用生图模型做局部修改：每轮基于指定底图版本，只改目标对象（颜色/材质/形状/替换素材），保护范围与非目标内容保持原样，连续多轮正确延续已确认修改。

## 输入
- /input/case.json：原图 + rounds[]（每轮 base_version/target_object/modification/protected）+ output_contract

## 输出
- /app/output/figure_rN.png：各轮修改结果
- /app/output/result.json：含 edit_records + final_figure + before_after + 校验结果

## 脚本
- scripts/version_guard.py：工单构建 + 版本链校验（底图衔接/对象命中/保护范围）。

## 最小调用示例
```bash
python3 scripts/version_guard.py build --case examples/example-case.json --out /tmp/edits.json
python3 scripts/version_guard.py check --edits /tmp/edits.json --result examples/example-result.json --out /tmp/check.json
```
examples/ 为合成示意（虚构），非正式答案。
