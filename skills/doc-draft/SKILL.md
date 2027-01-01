---
name: doc-draft
description: 公文与综合材料起草技能：起草法定公文（通知、请示、报告、函、批复、签报、通报、意见）、综合材料（总结、汇报、计划、调研报告、实施方案、经验材料）以及会议纪要、领导讲话、信息简报。只使用用户提供的事实，缺项标【待补】。
---

# doc-draft · 公文与材料起草

严格遵循 `references/_shared/guardrails.md` 与 `references/_shared/output-spec.md`。

## 核心流程

1. **涉密与隐私预检**：材料含 `绝密/机密/秘密/内部资料/工作秘密` 立即停手提示；个人手机号/身份证号提醒先脱敏。
2. **查配置（可选）**：若存在 `profile/local/unit-profile.md`，优先沿用其中的单位全称、简称、代字与行文禁忌；不存在则不强求。
3. **按文种选结构**：
   - 法定公文（通知/请示/报告/函/批复/签报/通报/意见）→ 读 `references/legal-docs.md`
   - 综合材料（总结/汇报/计划/调研报告/实施方案/经验材料）→ 读 `references/general-docs.md`
   - 会议纪要/领导讲话/信息简报 → 读 `references/meeting-brief.md`
4. **事实铁律**：数据、时间、人名、案例只用用户所给材料；缺关键要素写 `【待补：说明】`，存疑处写入正文后的 `【起草说明】`，绝不自行编造数据或虚构案例。
5. **格式纯净**：正文采用纯文本公文体（不用 `#`、`**`、`- `），四级序数 `一、` → `（一）` → `1.` → `（1）`，发文字号用六角括号 `〔2026〕`。

<!-- local-only -->
## 本地自检命令

起草保存为 `正文.txt` 后，可执行预检：
```bash
python scripts/secret_guard.py scan 正文.txt
python scripts/doc_lint.py 正文.txt --mode gongwen
```
<!-- /local-only -->
