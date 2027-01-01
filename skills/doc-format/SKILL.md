---
name: doc-format
description: 无痕 Word 排版交付技能：使用纯 Python 标准库将公文（红头、白头、材料、纪要、信函）或标书（含封面、多级大纲与偏离表）直接排成符合规范的 .docx 文档，并通过无痕审计校验，确保不写入 docProps 作者/软件名、tblCaption、rsid 或零宽字符。
---

# doc-format · 无痕 Word 排版交付

严格遵守逐字保真与无痕交付原则：排版不修改、不编造正文内容；生成的 `.docx` 绝不写入作者、软件名、时间戳或任何隐藏标记。

## 支持的版式

1. **公文 5 版式**（详细参数见 `references/gbt9704-spec.md`）：
   - `红头`：红色发文机关标志、发文字号（上行文可配签发人）、红色分隔线、标题、正文、落款、版记、奇偶页码。
   - `白头`：GB/T 9704 标准页面与正文样式，无红头版头。
   - `材料`：标准页面、标题、多级标题与正文/表格（无版记）。
   - `纪要`：红色纪要标志、期号、红色分隔线、出席列席与正文。
   - `信函`：首页页眉放机关标志与红色双线、首页页脚红色双线，次页起编页码。
2. **标书版式**（详细参数见 `references/bid-layout-spec.md`）：
   - `标书`：标准 A4 边距、数字多级大纲（`Heading1`–`Heading3` 供 Word 一键生成目录）、偏离表/业绩表跨页重复表头与浅灰底色、居中页码、可选 `--cover` 封面与页眉。

<!-- local-only -->
## 本地排版与无痕审计命令

```bash
# 公文排版（可选字体预设：standard / fangzheng-gbk）
python scripts/build_docx.py 正文.txt -o 成稿.docx --layout 红头 --meta meta.json --font-preset standard

# 标书排版（可选字体预设：bid-song / bid-yahei）
python scripts/build_docx.py 投标文件.md -o 投标文件.docx --layout 标书 --cover --meta bid_meta.json --font-preset bid-song

# 必跑：无痕拆包审计（必须输出 0 项违规）
python scripts/audit_clean_docx.py 成稿.docx
```
<!-- /local-only -->

## 无痕承诺（写入后可拆包验证）

- 不生成 `docProps/core.xml`、`docProps/app.xml`、`docProps/custom.xml` 或 `customXml/`；
- 不写 `w:tblCaption`、`w:rsid*`、`w:vanish`、XML 注释或工具标识字符串；
- 仅使用 Word 原生样式 ID（`Normal`、`Title`、`Subtitle`、`Heading1`–`Heading4`）；
- 自动过滤输入文本中的零宽字符（`\u200b`–`\u200d`、`\u2060`、`\ufeff`）。
