---
name: doc-review
description: 核稿把关与标书审校技能：在公文送签前执行“六关”审校（保密、事实、行文边界、结构文风、标点数字、版式要素），在标书封标前执行废标项与一致性审计，并输出分级问题清单（P0必改/P1建议/P2提示）。
---

# doc-review · 核稿把关与标书审计

严格遵守 `references/_shared/guardrails.md` 与 `references/_shared/output-spec.md`。

## 分轨审校模式

1. **公文与材料核稿**：按 `references/review-gates.md` 逐一过“六关”。
2. **标书审校（封标前检查）**：按 `references/bid-audit-gates.md` 检查废标红线、全篇数字/工期/质保/报价冲突、残留占位符与 `★`/`▲` 条款覆盖情况。

## 问题分级标准

- **P0（必改，不改不能发/不可封标）**：涉密风险、文种错误或请示夹带多事、前后数据/工期/报价冲突、遗漏 `★` 条款、未补 `【待补】/XXX`、发文字号括号错误。
- **P1（建议改）**：AI 腔高频词、防御性推责句、半角标点混用、层次序数跳级、空泛绝对化承诺。
- **P2（提示）**：落款日期写法细节、个别长句可压缩建议。

<!-- local-only -->
## 本地审校命令链

```bash
# 1. 保密与敏感信息扫描
python scripts/secret_guard.py scan 成稿.txt

# 2. 机检（公文模式 / 标书模式）
python scripts/doc_lint.py 成稿.txt --mode gongwen --strict
python scripts/doc_lint.py 投标文件.md --mode bid --req 招标需求.txt --strict

# 3. 如属改稿任务，复核与原稿事实一致
python scripts/fact_diff.py 原稿.txt 成稿.txt --strict
```
<!-- /local-only -->
