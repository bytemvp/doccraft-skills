#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline package builder: generates 4 zero-trace blank templates, docs, SHA256SUMS, and offline ZIP."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "shared" / "scripts"
TOOLS_DIR = ROOT / "tools"
for p in (str(SCRIPTS_DIR), str(TOOLS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import audit_clean_docx  # noqa: E402
import build_docx  # noqa: E402
import build_prompts  # noqa: E402
import security_audit  # noqa: E402

ZIP_DATE = (2020, 1, 1, 0, 0, 0)
ARCHIVE_TOP = "doccraft-skills-offline"


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def generate_templates(out_dir: Path) -> List[Path]:
    """Generate 4 zero-trace blank .docx templates and verify each with audit_clean_docx."""
    out_dir.mkdir(parents=True, exist_ok=True)
    specs: List[Tuple[str, str, List[str], str, dict, str, bool]] = [
        (
            "01-红头公文模板.docx",
            "红头正式发文模板（含发文机关标志、发文字号、分隔线、标题、正文、落款与版记）",
            [
                "关于【此处填写公文标题】的通知",
                "",
                "各有关单位：",
                "【此处粘贴正文。正文已设为仿宋_GB2312 三号、固定行距 28.9 磅、首行缩进 2 字符。】",
                "一、【一级标题：黑体三号】",
                "（一）【二级标题：楷体_GB2312 三号】",
                "1.【三级标题：仿宋_GB2312 三号】",
                "",
                "【此处填写发文机关全称】",
                "2026年【月】月【日】日",
            ],
            "红头",
            {
                "发文机关标志": "【此处填写发文机关名称】文件",
                "发文字号": "【代字】〔2026〕【序号】号",
                "抄送": "【抄送机关】",
                "印发机关": "【印发机关名称】",
                "印发日期": "2026年【月】月【日】日",
            },
            "standard",
            False,
        ),
        (
            "02-白头公文模板.docx",
            "通用白头公文/综合材料模板（通知、请示、报告、总结、汇报通用，A4 22×28 网格）",
            [
                "关于【此处填写标题】的【请示/通知/报告】",
                "",
                "【主送机关名称】：",
                "【此处粘贴正文首段。】",
                "一、【一级标题】",
                "（一）【二级标题】",
                "1.【三级标题】",
                "",
                "【此处填写单位或部门名称】",
                "2026年【月】月【日】日",
            ],
            "白头",
            {},
            "standard",
            False,
        ),
        (
            "03-会议纪要模板.docx",
            "会议纪要模板（红色纪要标志、期号、分隔线、议定事项与出席/列席占位）",
            [
                "【此处填写会议名称】纪要",
                "〔2026〕第【期号】期",
                "2026年【月】月【日】日，【主持人姓名及职务】主持召开【会议名称】，专题研究【议题概要】。现将会议议定事项纪要如下：",
                "一、【议定事项一】",
                "会议原则同意【具体意见】，由【牵头部门】负责落实，【时限】前完成。",
                "出席：【人员名单】。",
                "列席：【人员名单】。",
            ],
            "纪要",
            {"抄送": "【抄送范围】", "印发机关": "【印发机关】", "印发日期": "2026年【月】月【日】日"},
            "standard",
            False,
        ),
        (
            "04-政企标书模板.docx",
            "政企采购与信息化投标文件模板（含封面、Heading1-3 目录大纲与偏离表骨架）",
            [
                "# 1 投标函与核心口径摘要",
                "项目名称：【待补：项目名称】",
                "项目编号：【待补：项目编号】",
                "工期承诺：【待补：X日历天】",
                "质保承诺：【待补：X年免费质保】",
                "# 2 技术规格偏离表",
                "| 序号 | 招标条款编号 | 招标文件要求 | 投标响应说明 | 偏离情况 | 证明材料索引 |",
                "| --- | --- | --- | --- | --- | --- |",
                "| 1 | ★3.1 | 【待补：招标实质性要求】 | 完全响应，【待补：具体实现方式】 | 无偏离 | 见第3.1节 |",
                "# 3 总体技术方案",
                "## 3.1 总体架构设计",
                "【此处填写总体技术架构与国产化适配说明。】",
                "### 3.1.1 核心功能模块",
                "【此处填写核心模块设计与接口响应。】",
                "# 4 项目实施与售后服务",
                "## 4.1 实施里程碑计划",
                "【此处填写实施进度安排与验收交付物清单。】",
                "## 4.2 售后运维与应急预案",
                "【此处填写 7×24 响应时限与应急预案。】",
            ],
            "标书",
            {
                "项目名称": "【待补：项目名称】",
                "项目编号": "【待补：项目编号】",
                "投标人": "【待补：投标人全称】",
                "日期": "2026年【月】月【日】日",
                "页眉": "【待补：项目名称】投标文件",
            },
            "bid-song",
            True,
        ),
    ]

    written: List[Path] = []
    for fname, _desc, lines, layout, meta, preset, cover in specs:
        raw, _rep = build_docx.build_docx_bytes(lines, layout=layout, meta=meta, font_preset=preset, cover=cover)
        audit = audit_clean_docx.audit_docx(raw)
        if not audit["clean"]:
            raise RuntimeError(f"模板 {fname} 未通过无痕审计：{audit['violations']}")
        dest = out_dir / fname
        dest.write_bytes(raw)
        written.append(dest)

    readme_lines = [
        "# 免 Python 无痕空白 Word 模板",
        "",
        "适用场景：电脑未安装 Python 或禁用脚本运行，直接用 Word / WPS / 永中 Office 打开对应 `.docx` 模板。",
        "粘贴文字时请选择 **「只保留文本」**，即可直接沿用国标或标书规范格式。",
        "",
        "> 本目录所有模板均已通过无痕拆包审计：不含 `docProps` 作者/软件属性、不含 `tblCaption`、`rsid` 或零宽字符。",
        "",
        "| 文件名 | 适用场景 |",
        "|---|---|",
    ]
    for fname, desc, *_ in specs:
        readme_lines.append(f"| `{fname}` | {desc} |")
    (out_dir / "README.md").write_text("\n".join(readme_lines) + "\n", encoding="utf-8")
    return written


def generate_security_report(audit_res: Dict[str, object]) -> str:
    """Render 安全自查说明.md from AST audit results."""
    wl_lines = "\n".join(f"- {n}" for n in audit_res.get("whitelist_notes", [])) or "- 无"
    return (
        "# 内网入网安全自查说明\n\n"
        f"> 已审计 Python 文件总数：{audit_res['files_checked']}　AST 静态审计违规：**{len(audit_res['violations'])} 项**\n\n"
        "## 一、安全边界声明\n\n"
        "1. **零外联设计**：全仓库所有本地脚本均不导入任何公网通信模块（禁用 `urllib`、`requests`、`httpx`、`socket`、`http.client`、`openai`、`anthropic` 等），不发送、不上传任何文档内容。\n"
        "2. **零第三方依赖**：全部 Python 脚本仅依赖 Python 3.9+ 标准库，不含闭源二进制文件或动态代码执行（禁用 `eval`、`exec`、`compile`、`__import__`、`subprocess`）。\n"
        "3. **无后台常驻自主 Agent**：所有工具箱操作、脱敏、机检与 Word 排版均由人工点击或显式执行命令触发。\n"
        "4. **生成文档极简无痕**：生成 `.docx` 不写入 `docProps/`（无作者、软件、公司、时间戳）、不写入 `customXml/`、`w:tblCaption`、`w:rsid*` 或零宽字符。\n\n"
        "## 二、本机回环界面白名单说明\n\n"
        f"{wl_lines}\n\n"
        "## 三、包完整性校验方法\n\n"
        "在解压后的离线包根目录执行以下命令，核对 `SHA256SUMS.txt`：\n\n"
        "```powershell\n"
        "# Windows PowerShell\n"
        "Get-Content SHA256SUMS.txt | ForEach-Object { $h,$p = $_ -split '  ',2; "
        "if ((Get-FileHash $p -Algorithm SHA256).Hash.ToLower() -ne $h) { Write-Error \"Mismatch: $p\" } }\n"
        "```\n\n"
        "```bash\n"
        "# macOS / Linux / 国产信创终端\n"
        "sha256sum -c SHA256SUMS.txt\n"
        "```\n"
    )


def generate_offline_guide() -> str:
    """Render 离线使用指南.md for non-technical intranet users."""
    return (
        "# 离线包使用指南（零门槛三步上手）\n\n"
        "本离线包专为内网电脑、保密环境或不想折腾命令行的办公人员准备，**零联网、零第三方依赖**。\n\n"
        "---\n\n"
        "## 方式一：双击启动本机零联网网页工具箱（最推荐）\n\n"
        "1. Windows 双击 `offline\\启动工具箱.bat`（macOS 双击 `offline/启动工具箱.command`，Linux 运行 `bash offline/启动工具箱.sh`）。\n"
        "2. 浏览器自动打开 `http://127.0.0.1:8765/`（仅本机可访问，不联网、不保存正文）。\n"
        "3. 在网页里直接点按钮完成：**① 复制提示词**、**② 涉密扫描与双向脱敏还原**、**③ 公文/标书机检**、**④ 改稿事实核对**、**⑤ 一键导出无痕 Word 与体检**。\n\n"
        "---\n\n"
        "## 方式二：电脑没装 Python（零命令直接使用）\n\n"
        "1. **写稿/改稿**：打开 `dist/bundles/` 里的 `公文全流程.md` 或 `标书全流程.md`，全选复制贴到单位内网大模型对话开头。\n"
        "2. **排版**：直接用 Word / WPS 打开 `offline/templates/` 下的 4 套无痕空白 `.docx` 模板（红头/白头/纪要/标书），粘贴正文时选择**「只保留文本」**。\n\n"
        "---\n\n"
        "## 方式三：给本地 Agent 工具一键安装（如离线环境装有 Claude Code / Codex / Cursor 等）\n\n"
        "- Windows 双击根目录 **`一键安装.bat`**\n"
        "- macOS 双击根目录 **`一键安装.command`**\n"
        "- Linux 终端执行 **`bash install.sh`**\n\n"
        "脚本会自动检测本机已安装的 Agent 工具并安全升级（旧版自动备份至 `doccraft-backups/`）。\n"
    )


def _collect_offline_files(root: Path) -> List[Tuple[str, Path]]:
    """Collect relative POSIX path and Path for every deliverable file."""
    fixed_files = [
        "README.md",
        "安全自查说明.md",
        "离线使用指南.md",
        "一键安装.bat",
        "一键安装.command",
        "install.ps1",
        "install.sh",
    ]
    dirs = [
        ("skills", lambda p: True),
        ("shared", lambda p: True),
        ("profile", lambda p: "local" not in p.relative_to(root / "profile").parts),
        ("tools", lambda p: True),
        ("offline", lambda p: True),
        ("dist/prompts", lambda p: True),
        ("dist/bundles", lambda p: True),
    ]
    collected: List[Tuple[str, Path]] = []
    for name in fixed_files:
        p = root / name
        if p.is_file():
            collected.append((name, p))
    for dname, pred in dirs:
        dpath = root / dname
        if not dpath.is_dir():
            continue
        for p in sorted(dpath.rglob("*")):
            if not p.is_file():
                continue
            if "__pycache__" in p.parts or p.suffix in (".pyc", ".zip"):
                continue
            if not pred(p):
                continue
            collected.append((p.relative_to(root).as_posix(), p))
    collected.sort(key=lambda item: item[0])
    return collected


def build_offline_package(root: Path = ROOT, out_zip: Optional[Path] = None) -> Dict[str, object]:
    """Build prompts, templates, security report, SHA256SUMS, and offline ZIP archive."""
    build_prompts.build_prompts(root)
    templates = generate_templates(root / "offline" / "templates")
    audit_res = security_audit.audit_repo(root)
    if not audit_res["clean"]:
        raise RuntimeError(f"安全审计未通过，拒绝打包：{audit_res['violations']}")

    (root / "安全自查说明.md").write_text(generate_security_report(audit_res), encoding="utf-8")
    (root / "离线使用指南.md").write_text(generate_offline_guide(), encoding="utf-8")

    files = _collect_offline_files(root)
    sha_lines: List[str] = []
    for rel, path in files:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        sha_lines.append(f"{digest}  {rel}")
    sha_content = "\n".join(sha_lines) + "\n"
    (root / "SHA256SUMS.txt").write_text(sha_content, encoding="utf-8")

    zip_path = out_zip or (root / "dist" / "doccraft-skills-offline.zip")
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w") as zf:
        for rel, path in files:
            zi = zipfile.ZipInfo(f"{ARCHIVE_TOP}/{rel}", date_time=ZIP_DATE)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 3
            zi.external_attr = 0o755 << 16 if rel.endswith((".sh", ".command")) else 0o644 << 16
            zf.writestr(zi, path.read_bytes(), compresslevel=9)
        zi_sha = zipfile.ZipInfo(f"{ARCHIVE_TOP}/SHA256SUMS.txt", date_time=ZIP_DATE)
        zi_sha.compress_type = zipfile.ZIP_DEFLATED
        zi_sha.create_system = 3
        zi_sha.external_attr = 0o644 << 16
        zf.writestr(zi_sha, sha_content.encode("utf-8"), compresslevel=9)

    return {
        "zip_path": str(zip_path),
        "files_count": len(files) + 1,
        "templates": [str(t) for t in templates],
        "security_files_checked": audit_res["files_checked"],
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(description="构建 doccraft-skills 离线完整交付包（含空白模板、工具箱与校验清单）")
    parser.add_argument("--out", type=Path, help="输出 ZIP 路径（默认 dist/doccraft-skills-offline.zip）")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式结果")
    args = parser.parse_args(argv)

    try:
        res = build_offline_package(ROOT, out_zip=args.out)
    except Exception as exc:
        print(f"构建失败：{exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"离线交付包构建成功：{res['zip_path']}")
        print(f"包含文件：{res['files_count']} 个（含 4 套无痕空白模板、SHA256SUMS.txt 与安全自查说明）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
