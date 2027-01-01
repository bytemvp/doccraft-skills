# doccraft-skills

一套从零独立编写、纯 Python 标准库驱动、零第三方依赖、零外联的**个人公文与标书写作技能套件**。覆盖**通用政企公文（GB/T 9704-2012）**与**政企采购/信息化软件服务标书**两大场景，支持本地 Agent 工具、网页大模型和内网离线电脑。

---

## 30 秒找到最省事的用法

| 你是谁 / 你在什么环境 | 最简单的用法（零命令行） |
|---|---|
| **不懂技术的办公人员 / 内网电脑** | 解压 `dist/doccraft-skills-offline.zip`，双击 **`offline/启动工具箱.bat`**（macOS 双击 `offline/启动工具箱.command`），在弹出的浏览器里点按钮完成全部操作。**电脑没装 Python？** 直接用 `offline/templates/` 里的 4 套空白 Word 模板 + `dist/bundles/` 提示词合集 |
| **本地 Agent 用户（最省事一键装）** | Windows 双击根目录 **`一键安装.bat`**；macOS 双击 **`一键安装.command`**；Linux 终端运行 **`bash install.sh`**。自动探测本机全部 Agent 工具并安全备份升级 |
| **已打开 Agent，不想点任何脚本** | 直接把下方「**让 Agent 自己装**」的话发给你的 AI 助手，它会自动完成自包含安装 |
| **网页大模型（DeepSeek / 豆包 / Kimi / 内网大模型）** | 不用安装，直接复制 [dist/bundles/公文全流程.md](dist/bundles/公文全流程.md) 或 [dist/bundles/标书全流程.md](dist/bundles/标书全流程.md) 贴到新对话开头 |

---

## 一、让 Agent 自己装（一键复制话术）

### 方式 A：本地目录版（你已经把本文件夹拷到了电脑上）

把下面这段话直接发给你的 Agent（把路径换成你实际存放的文件夹路径）：

```text
请运行 d:\projects\bytemvp\doccraft-skills\tools\install.py，把这套技能安装到你当前使用的本地 skills 目录中（如不确定目录可用 --auto 自动探测）。请直接执行安全自包含安装，不要修改现有其他技能，装完后告诉我有哪些技能可用。
```

### 方式 B：Git 仓库版（公开或内网 Git 托管地址）

```text
请克隆或下载我的 doccraft-skills 仓库，进入目录后运行 python tools/install.py --auto，将 skills/ 下全部 6 个技能以自包含方式安装到你的 skills 目录（自动附带 shared/ 规范与脚本）。安装完成后运行 python tools/install.py --doctor 检查并汇报状态。
```

---

## 二、桌面一键安装与日常维护

### 1. 一键安装（Windows / macOS / Linux）

- **Windows（图形双击）**：直接双击根目录 **`一键安装.bat`**（自动检测 Python 3.9+；未安装时会给出中文下载链接及“勾选 Add python.exe to PATH”提醒，同时提示免 Python 替代用法）。
- **Windows（PowerShell）**：
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\install.ps1
  ```
- **macOS（访达双击 / 终端）**：双击 **`一键安装.command`**，或在终端运行 `bash install.sh`。
- **Linux / 国产信创**：终端运行 `bash install.sh`。

### 2. 安全升级、体检与卸载

- **增量安全升级**：再次运行一键安装脚本即可。内容未变的技能会跳过；有更新时，旧版会自动备份到同级 `doccraft-backups/<时间戳>/` 再写入新版，绝不覆盖丢失你手改的文件。
- **预览而不写入**：`python tools/install.py --auto --dry-run`
- **只读体检**：`python tools/install.py --doctor`（查看 Python 版本、已识别工具与更新状态）
- **一键卸载**：`python tools/install.py --auto --uninstall --yes`（或指定 `--target antigravity`）

---

## 三、内网离线包与本机零联网工具箱

运行打包命令可直接生成面向内网分发的一站式离线包 `dist/doccraft-skills-offline.zip`（内含全部技能、提示词、网页工具箱、4 套免 Python 空白模板、`安全自查说明.md`、`离线使用指南.md` 与 `SHA256SUMS.txt`）：

```bash
python tools/build_offline.py
```

### 本机零联网网页工具箱（`offline/toolbox.py`）

双击 `offline/启动工具箱.bat`（Windows）/ `offline/启动工具箱.command`（macOS）/ `bash offline/启动工具箱.sh`（Linux），仅绑定本机回环地址 **`http://127.0.0.1:8765`**（局域网不可访问、零外联、正文不落盘）：

1. **① 提示词一键复制**：公文全流程 / 标书全流程合集及 6 份单技能提示词。
2. **② 保密扫描与脱敏**：支持导入 `.docx`/`.txt`/`.md` 扫密级标识与身份证/手机号/统一社会信用代码，本地一键脱敏并生成映射 JSON，改稿后再一键还原。
3. **③ 公文与标书机检**：公文规则检查，或标书模式逐条核对招标 `★`/`▲` 实质性条款、占位符与项目编号/工期/质保/报价前后冲突。
4. **④ 改稿事实核对**：左右比对原稿与改后稿，防止数字、金额、工期与文号在润色时丢失或被改写。
5. **⑤ 无痕 Word 排版与体检**：生成红头/白头/材料/纪要/信函/标书 `.docx` 并即时拆包校验；也支持上传任意 `.docx` 单独检查隐藏标记。

### 4 套免 Python 无痕空白模板（`offline/templates/`）

如果内网电脑连 Python 都没有，直接用 Word / WPS 打开 `offline/templates/`：
- `01-红头公文模板.docx`
- `02-白头公文模板.docx`
- `03-会议纪要模板.docx`
- `04-政企标书模板.docx`

---

## 四、6 个模块化技能

| 技能 | 职责 |
|---|---|
| [`doc-router`](skills/doc-router/SKILL.md) | 总控路由：判断文种、行文方向、公文/标书双轨分流与轻重路线 |
| [`doc-draft`](skills/doc-draft/SKILL.md) | 公文与材料起草：8 类法定公文 + 6 类综合材料 + 纪要/讲话/简报 |
| [`doc-bid`](skills/doc-bid/SKILL.md) | 标书专属起草与响应：技术方案、偏离表、团队业绩、售后应急、`★` 项核对 |
| [`doc-polish`](skills/doc-polish/SKILL.md) | 去 AI 味与语体校准：删空话套话、去防御免责词、上下行语气校准、事实保真 |
| [`doc-review`](skills/doc-review/SKILL.md) | 核稿把关：公文六关核稿 + 标书废标项与一致性审查 + 本地机检联动 |
| [`doc-format`](skills/doc-format/SKILL.md) | 无痕排版交付：调用纯标准库 `build_docx.py` 生成干净 `.docx` 并执行无痕校验 |

---

## 五、极致无痕与安全保障

- **无隐藏标记承诺**：生成的 `.docx` 经 [audit_clean_docx.py](shared/scripts/audit_clean_docx.py) 强制拆包检验——不含 `docProps/core.xml`、`docProps/app.xml`、`customXml/`、`w:tblCaption`、`w:rsid*`、`w:vanish`、XML 注释或任何工具名称指纹，并自动过滤零宽字符（`\u200b`–`\u200d`、`\u2060`、`\ufeff`）。
- **个人与企业自定义配置**：将 `profile/` 下的示例复制到 `profile/local/`（已在 `.gitignore` 中忽略）维护你的单位画像、投标企业骨架与禁用词表。
- **全仓安全审计与测试**：
  ```bash
  python tools/security_audit.py --strict
  python -m unittest discover -s tests -v
  ```
