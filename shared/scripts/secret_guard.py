#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Secrecy scanner and reversible PII/commercial desensitizer (pure Python stdlib).

Commands:
  scan <file> [--extra word1,word2] [--json]
  mask <file> -o <masked_file> --map <map.json> [--names 张三,李四] [--orgs 甲公司] [--json]
  unmask <file> --map <map.json> -o <restored_file> [--json]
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
from typing import Dict, List, Optional, Sequence, Tuple

SECRECY_RE = re.compile(r"绝密|机密|秘密|内部资料|工作秘密")
ID_CARD_RE = re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")
PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
USCC_RE = re.compile(r"(?<![0-9A-Za-z])[0-9A-HJ-NPQRTUWXY]{2}\d{6}[0-9A-HJ-NPQRTUWXY]{10}(?![0-9A-Za-z])")
BANK_RE = re.compile(r"(?<!\d)\d{16,19}(?!\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def read_input_text(path: Path) -> str:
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


def scan_text(text: str, extra_terms: Optional[Sequence[str]] = None) -> Dict[str, object]:
    """Scan text for secrecy markings and PII / commercial codes."""
    hits: List[Dict[str, object]] = []
    patterns: List[Tuple[str, str, re.Pattern]] = [
        ("secrecy", "涉密标识", SECRECY_RE),
        ("id_card", "身份证号", ID_CARD_RE),
        ("phone", "手机号", PHONE_RE),
        ("uscc", "统一社会信用代码", USCC_RE),
        ("bank", "银行卡号", BANK_RE),
        ("email", "邮箱", EMAIL_RE),
    ]
    for idx, line in enumerate(text.splitlines(), start=1):
        claimed: List[Tuple[int, int]] = []
        for kind, label, pat in patterns:
            for m in pat.finditer(line):
                span = (m.start(), m.end())
                if kind != "secrecy" and any(span[0] < e and s < span[1] for s, e in claimed):
                    continue
                if kind in ("id_card", "uscc", "bank", "phone", "email"):
                    claimed.append(span)
                hits.append({"line": idx, "kind": kind, "label": label, "value": m.group(0)})
        for term in (extra_terms or ()):
            if term and term in line:
                hits.append({"line": idx, "kind": "custom", "label": "自定义敏感词", "value": term})
    has_secrecy = any(h["kind"] == "secrecy" for h in hits)
    return {"has_secrecy": has_secrecy, "total": len(hits), "hits": hits}


def mask_text(
    text: str,
    *,
    names: Optional[Sequence[str]] = None,
    orgs: Optional[Sequence[str]] = None,
) -> Tuple[str, Dict[str, str]]:
    """Replace sensitive strings with deterministic reversible placeholders."""
    mapping: Dict[str, str] = {}
    counters: Dict[str, int] = {}
    out = text

    def get_token(prefix: str, original: str) -> str:
        for k, v in mapping.items():
            if v == original:
                return k
        counters[prefix] = counters.get(prefix, 0) + 1
        tok = f"[{prefix}_{counters[prefix]:02d}]"
        mapping[tok] = original
        return tok

    # Replace explicit names and orgs first (longest-first)
    for prefix, items in (("单位", orgs or ()), ("人名", names or ())):
        for item in sorted({x.strip() for x in items if x and x.strip()}, key=len, reverse=True):
            if item in out:
                out = out.replace(item, get_token(prefix, item))

    # Replace regex-matched identifiers
    for prefix, pat in (
        ("身份证", ID_CARD_RE),
        ("信用代码", USCC_RE),
        ("银行卡", BANK_RE),
        ("手机", PHONE_RE),
        ("邮箱", EMAIL_RE),
    ):
        out = pat.sub(lambda m, p=prefix: get_token(p, m.group(0)), out)

    return out, mapping


def unmask_text(text: str, mapping: Dict[str, str]) -> str:
    """Restore masked placeholders back to original values."""
    out = text
    for tok in sorted(mapping.keys(), key=len, reverse=True):
        out = out.replace(tok, mapping[tok])
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(description="涉密拦截与敏感信息可逆脱敏工具（纯标准库）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_scan = sub.add_parser("scan", help="扫描涉密标识与敏感信息")
    p_scan.add_argument("file", type=Path)
    p_scan.add_argument("--extra", default="", help="附加敏感词（逗号分隔）")
    p_scan.add_argument("--json", action="store_true")

    p_mask = sub.add_parser("mask", help="本地脱敏并生成映射表")
    p_mask.add_argument("file", type=Path)
    p_mask.add_argument("-o", "--output", type=Path, required=True)
    p_mask.add_argument("--map", type=Path, required=True)
    p_mask.add_argument("--names", default="", help="需要替换的人名（逗号分隔）")
    p_mask.add_argument("--orgs", default="", help="需要替换的单位名（逗号分隔）")
    p_mask.add_argument("--json", action="store_true")

    p_unmask = sub.add_parser("unmask", help="根据映射表还原脱敏文本")
    p_unmask.add_argument("file", type=Path)
    p_unmask.add_argument("--map", type=Path, required=True)
    p_unmask.add_argument("-o", "--output", type=Path, required=True)
    p_unmask.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    if not args.file.is_file():
        print(f"错误：找不到文件 {args.file}", file=sys.stderr)
        return 2

    if args.cmd == "scan":
        extra = [x.strip() for x in args.extra.split(",") if x.strip()]
        res = scan_text(read_input_text(args.file), extra_terms=extra)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"扫描完成：共发现 {res['total']} 处敏感项" + ("（含涉密标识，请立即停止外发！）" if res["has_secrecy"] else ""))
            for h in res["hits"]:
                print(f"  第{h['line']}行 [{h['label']}]：{h['value']}")
        return 1 if res["has_secrecy"] else 0

    if args.cmd == "mask":
        if args.file.suffix.lower() == ".docx":
            print("错误：mask 子命令仅支持纯文本输入（.txt / .md）", file=sys.stderr)
            return 2
        names = [x.strip() for x in args.names.split(",") if x.strip()]
        orgs = [x.strip() for x in args.orgs.split(",") if x.strip()]
        masked, mapping = mask_text(read_input_text(args.file), names=names, orgs=orgs)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.map.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(masked, encoding="utf-8")
        args.map.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
        res = {"output": str(args.output), "map": str(args.map), "masked_count": len(mapping)}
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"脱敏完成：已输出 {args.output}，替换 {len(mapping)} 项，映射表保存至 {args.map}")
        return 0

    if args.cmd == "unmask":
        if not args.map.is_file():
            print(f"错误：找不到映射表 {args.map}", file=sys.stderr)
            return 2
        mapping = json.loads(args.map.read_text(encoding="utf-8-sig"))
        restored = unmask_text(read_input_text(args.file), mapping)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(restored, encoding="utf-8")
        res = {"output": str(args.output), "restored_keys": len(mapping)}
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"还原完成：已输出 {args.output}（共还原规则 {len(mapping)} 条）")
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
