#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Before/after fact-preservation diff tool (pure Python stdlib).

Extracts numbers with units, percentages, amounts, dates, document numbers,
project codes, book/document titles 《...》, and 【待补...】 markers from both
original and revised texts (.txt / .md / .docx) and flags dropped or added facts.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Sequence

DRAFT_NOTE_RE = re.compile(r"^\s*(?:#{1,6}\s*|\*{2})?【起草说明】(?:\*{2})?\s*$")
TOKEN_PATTERNS = (
    ("docno", re.compile(r"[〔\[【](?:19|20)\d{2}[〕\]】]\s*\d{1,5}号")),
    ("code", re.compile(r"\b[A-Z]{2,8}-\d{4}-\d{2,6}\b")),
    ("date", re.compile(r"(?:19|20)\d{2}年\d{1,2}月(?:\d{1,2}日)?|(?:19|20)\d{2}[-/]\d{1,2}[-/]\d{1,2}")),
    ("title", re.compile(r"《[^》\n]{1,40}》")),
    ("placeholder", re.compile(r"【待补[^】\n]*】")),
    ("metric", re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?\s*(?:%|％|‰|万元|亿元|元|日历天|工作日|天|个月|年|小时|分钟|人|家|项|个|次|台|套|件|份|名|平方米|公里|米|吨|千瓦)")),
)


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def read_text_any(path: Path) -> str:
    if path.suffix.lower() == ".docx":
        raw = path.read_bytes()
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            lines: List[str] = []
            for name in sorted(zf.namelist()):
                if name == "word/document.xml" or re.fullmatch(r"word/(?:header|footer)\d*\.xml", name):
                    root = ET.fromstring(zf.read(name))
                    for p in root.iter():
                        if p.tag.endswith("}p"):
                            txt = "".join(t.text or "" for t in p.iter() if t.tag.endswith("}t"))
                            if txt:
                                lines.append(txt)
            return "\n".join(lines)
    raw_bytes = path.read_bytes()
    try:
        return raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw_bytes.decode("gb18030")


def strip_draft_note(text: str) -> str:
    out: List[str] = []
    for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if DRAFT_NOTE_RE.match(ln):
            break
        out.append(ln)
    return "\n".join(out)


def extract_facts(text: str) -> Counter:
    """Extract normalized fact tokens from text."""
    body = strip_draft_note(text)
    counts: Counter = Counter()
    masked = body
    for kind, pat in TOKEN_PATTERNS:
        for m in pat.finditer(masked):
            val = re.sub(r"[\s,]", "", m.group(0))
            counts[(kind, val)] += 1
        masked = pat.sub(" ", masked)
    return counts


def compare_facts(original_text: str, revised_text: str) -> Dict[str, object]:
    """Compare facts between original and revised texts."""
    orig = extract_facts(original_text)
    rev = extract_facts(revised_text)

    missing: List[str] = []
    added: List[str] = []

    for key, cnt in orig.items():
        diff = cnt - rev.get(key, 0)
        if diff > 0:
            missing.extend([key[1]] * diff)

    for key, cnt in rev.items():
        diff = cnt - orig.get(key, 0)
        if diff > 0:
            added.extend([key[1]] * diff)

    return {
        "consistent": not missing and not added,
        "missing": missing,
        "added": added,
        "original_count": sum(orig.values()),
        "revised_count": sum(rev.values()),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(description="改稿前后关键事实/数字/金额/日期/文号一致性比对（纯标准库）")
    parser.add_argument("original", type=Path, help="原稿文件（.txt / .md / .docx）")
    parser.add_argument("revised", type=Path, help="改后文件（.txt / .md / .docx）")
    parser.add_argument("--strict", action="store_true", help="发现差异时返回退出码 1")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    args = parser.parse_args(argv)

    for p in (args.original, args.revised):
        if not p.is_file():
            print(f"错误：找不到文件 {p}", file=sys.stderr)
            return 2

    res = compare_facts(read_text_any(args.original), read_text_any(args.revised))
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        if res["consistent"]:
            print(f"事实核对通过：共核对 {res['original_count']} 项事实标记，无增删改动。")
        else:
            print("事实核对发现差异：")
            if res["missing"]:
                print("  原稿有但改后缺失：" + "、".join(res["missing"]))
            if res["added"]:
                print("  改后新增（疑似编造）：" + "、".join(res["added"]))

    if args.strict and not res["consistent"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
