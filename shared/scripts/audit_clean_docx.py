#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Zero-trace forensic auditor for .docx files (pure Python stdlib).

Verifies that a generated .docx contains:
  1. Valid ZIP structure with required OOXML parts.
  2. Well-formed XML in all .xml / .rels parts.
  3. Zero docProps/* or customXml/* entries (no author/company/software metadata).
  4. Zero forbidden XML constructs (tblCaption, rsid, w:vanish, w:webHidden, XML comments, tool strings).
  5. Only native Word style IDs in word/styles.xml.
  6. Zero zero-width characters inside XML text nodes.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Union

ALLOWED_STYLE_IDS = frozenset({"Normal", "Title", "Subtitle", "Heading1", "Heading2", "Heading3", "Heading4"})
REQUIRED_PARTS = ("word/document.xml", "[Content_Types].xml", "_rels/.rels")
FORBIDDEN_LITERALS = (
    "tblCaption",
    "rsid",
    "w:vanish",
    "w:webHidden",
    "<!--",
    "python-docx",
    "openpyxl",
    "doccraft",
    "gongwen-skills",
    "gongwen-review",
    "GongwenTitle",
    "gw:",
)
ZERO_WIDTH_CHARS = ("\u200b", "\u200c", "\u200d", "\u2060", "\ufeff")
W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def audit_docx(source: Union[Path, bytes]) -> Dict[str, object]:
    """Audit a .docx file path or bytes buffer and return detailed report dict."""
    violations: List[str] = []
    if isinstance(source, Path):
        data = source.read_bytes()
    else:
        data = source

    try:
        zf = zipfile.ZipFile(io.BytesIO(data), "r")
    except zipfile.BadZipFile as exc:
        return {"clean": False, "violations": [f"无效的 ZIP/DOCX 文件：{exc}"], "parts": []}

    with zf:
        names = zf.namelist()
        for req in REQUIRED_PARTS:
            if req not in names:
                violations.append(f"缺少必要部件：{req}")

        for name in names:
            low = name.lower()
            if low.startswith("docprops/") or "/docprops/" in low:
                violations.append(f"存在元数据目录条目：{name}")
            if low.startswith("customxml/") or "/customxml/" in low:
                violations.append(f"存在 customXml 条目：{name}")

            if low.endswith(".xml") or low.endswith(".rels"):
                raw_bytes = zf.read(name)
                try:
                    text = raw_bytes.decode("utf-8")
                except UnicodeDecodeError:
                    violations.append(f"非 UTF-8 编码 XML：{name}")
                    continue

                for lit in FORBIDDEN_LITERALS:
                    if re.search(re.escape(lit), text, re.IGNORECASE):
                        violations.append(f"{name} 出现禁用标记或工具指纹：{lit}")

                try:
                    root = ET.fromstring(raw_bytes)
                except ET.ParseError as exc:
                    violations.append(f"XML 解析失败（{name}）：{exc}")
                    continue

                for elem in root.iter():
                    if elem.text:
                        for zw in ZERO_WIDTH_CHARS:
                            if zw in elem.text:
                                violations.append(f"{name} 文本节点含零宽字符 U+{ord(zw):04X}")
                    if elem.tail:
                        for zw in ZERO_WIDTH_CHARS:
                            if zw in elem.tail:
                                violations.append(f"{name} 文本尾含零宽字符 U+{ord(zw):04X}")

                if name == "word/styles.xml":
                    for st in root.findall(f"{W_NS}style"):
                        sid = st.get(f"{W_NS}styleId")
                        if sid and sid not in ALLOWED_STYLE_IDS:
                            violations.append(f"word/styles.xml 包含非原生样式 ID：{sid}")

    return {"clean": len(violations) == 0, "violations": violations, "parts": names}


def main(argv: Optional[Sequence[str]] = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(description="拆包检查 .docx 是否包含隐藏标记、元数据或工具指纹")
    parser.add_argument("file", type=Path, help="待审计的 .docx 文件")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    args = parser.parse_args(argv)

    if not args.file.is_file():
        print(f"错误：找不到文件 {args.file}", file=sys.stderr)
        return 2

    res = audit_docx(args.file)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        if res["clean"]:
            print(f"审计通过（0 项违规）：{args.file}（共 {len(res['parts'])} 个标准部件，无元数据与隐藏标记）")
        else:
            print(f"审计未通过（{len(res['violations'])} 项违规）：{args.file}")
            for v in res["violations"]:
                print(f"  - {v}")
    return 0 if res["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
