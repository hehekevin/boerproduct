# worklog — formula-parse 重做 v2（challenge-7c37626c）

## 1. 三轮 0 分根因时间线（第3-4期）

| Attempt | 结果 | 根因 |
|---|---|---|
| 71333 | 0 分 | mathml2latex.py 标准 XML 解析器读真实出版商 XML：DOCTYPE + 命名实体（&eta; &Delta; &plusmn;）解析抛异常 → 全公式转换失败 → 产物空 → 0 分 |
| 72098 | 0 分 | 同一解析根因未修复，同样空产物 |
| 72479 | 排队中 | 同事加三级容错摆脱空产物 |

共同根因：**转换链任意一环对畸形输入直接失败不降级 → result 空 → 无从评起**。
教训：产物非空是生命线，每环都要"畸形输入也输出可用结果"。

## 2. v1 基线（第5期，65.67 分，outcome=partial Solid）

v1 = 五级容错 mathml2latex + result_scaffold（scaffold/ensure）+ formula_check + schema_guard，
五步线性流程，产物非空。得分 66（period3 同分），卡在 "Solid — refine for a more complete and
rigorous solution"：**方向对，但严谨度不够**——缺「讲得清/算得回」的确定性机制证明。

## 3. v2 增量（本次，对齐四问中两个低分项）

1. **新增 symbol_audit.py**：符号对账（公式 latex 符号 vs 变量表，机器枚举无定义符号，强制 gaps）
   + 安全复算（白名单 eval，相对误差 >1% 判 conflict）。
2. **讲得清**：符号对账强制化——公式出现但无定义的符号不得按常识猜，补定义或标推断并进
   human_review。
3. **算得回**：独立重算留痕——expected/computed 相对误差判定 + --recompute 白名单安全求值。
4. **references/formula-rules.md**：符号三级分类、复算规则、推导步骤格式，补齐生态文档。
5. SKILL.md 增补 symbol_audit 两步命令，五步内嵌符号对账与复算。

## 4. 本地自检

- mathml2latex、result_scaffold、formula_check、schema_guard 沿用 v1 已验证版本（本地五类输入全部非空）。
- symbol_audit.py 本地对示意结果跑通：能识别希腊字母与 ASCII 单字符符号、白名单复算安全。

## 5. 遗留与说明

- mtable 大矩阵转换仍 partial；多字母缩写不拆解（整体登记）；公式图像需先经 OCR/PDF。
- 未预置正式案例答案；正式案例由平台提供。
- 第5期适配：复用第4期 Skill 本体，新增符号对账/复算脚本；GITHUB_URL 指向 week5/v2。