---
name: doc-polish
description: 去AI味润色与语体校准技能：改写AI味过重的公文、综合材料或标书文本，删除空洞高频词与防御性免责套话，按上行/平行/下行校准语气，并严格保持原有事实、数字、日期与承诺不变。
---

# doc-polish · 去 AI 味润色与语体校准

严格遵守 `references/_shared/guardrails.md` 与 `references/_shared/output-spec.md`。

## 改稿原则（保真第一，润色第二）

1. **事实绝对保真**：原文的每一个数字、百分比、金额、日期、工期、人名、机构名、文号、书名号和实质性承诺**一个不能丢、一个不能改、一个不能编**。
2. **去 AI 味**：读 `references/anti-ai-style.md`，把“赋能、抓手、闭环、全链条、生态体系、毋庸置疑、总而言之”等虚词替换为具体主语、动作和结果。
3. **去防御性与校语体**：读 `references/tone-and-stance.md`，删掉“仅供参考”“结合实际自行调整”等推责尾巴；通知改要求口气、请示给倾向意见、标书改实证回应。
4. **结构自然**：合并过度碎裂的短句，理顺因果链条，避免“首先、其次、最后”机械排比。

<!-- local-only -->
## 本地对比与检查命令

改稿保存为 `改后.txt` 后，强制比对事实是否受损并复查 AI 词：
```bash
python scripts/fact_diff.py 原稿.txt 改后.txt --strict
python scripts/doc_lint.py 改后.txt --mode gongwen
```
<!-- /local-only -->
