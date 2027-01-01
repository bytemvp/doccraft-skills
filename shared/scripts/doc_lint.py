#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Dual-track document linter for official documents and bids (pure Python stdlib).

Supports .txt, .md, and .docx files. Stops reading at standalone 【起草说明】.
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
from typing import Dict, List, Optional, Sequence

SECRECY_PATTERNS = (
    ("SEC-001", "P0", re.compile(r"绝密|机密|秘密")),
    ("SEC-002", "P0", re.compile(r"内部资料|工作秘密")),
)

AI_CLICHES = (
    "赋能",
    "抓手",
    "闭环",
    "全链条",
    "生态体系",
    "多措并举",
    "毋庸置疑",
    "总而言之",
    "综上所述",
    "值得一提",
    "显著提升",
    "深度融合",
)

DEFENSIVE_PHRASES = (
    "仅供参考",
    "建议考虑",
    "供参考",
    "结合实际情况自行调整",
    "不构成任何承诺",
)

BAD_DOCNO_RE = re.compile(r"[发办字号厅委局]\s*[\[【(](?:19|20)\d{2}[\]】)]\s*第?\d+号")
MIXED_PUNCT_RE = re.compile(r"[\u4e00-\u9fff][,:;()]\s*[\u4e00-\u9fff]")
ISO_SIGNOFF_DATE_RE = re.compile(r"^\s*(?:19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\s*$")
DRAFT_NOTE_RE = re.compile(r"^\s*(?:#{1,6}\s*|\*{2})?【起草说明】(?:\*{2})?\s*$")

H1_RE = re.compile(r"^\s*[一二三四五六七八九十百]+[、]")
H2_RE = re.compile(r"^\s*（[一二三四五六七八九十百]+）")
H3_RE = re.compile(r"^\s*\d{1,2}\.\s*\S")
H4_RE = re.compile(r"^\s*（\d{1,2}）")

BID_PLACEHOLDER_RE = re.compile(r"【待补[^】]*】|(?<![A-Za-z])XXX(?![A-Za-z])|待填|待定|(?<![A-Za-z])TBD(?![A-Za-z])")
BID_EXAGGERATE_RE = re.compile(r"绝对保证|100%无故障|行业唯一|全国第一|绝对领先")
BID_CODE_RE = re.compile(r"项目编号[：:]\s*([A-Za-z0-9\-_/]+)")
BID_DURATION_RE = re.compile(r"(?:工期|交付周期|服务期限|实施周期)[：:为]?\s*(\d+(?:\.\d+)?\s*(?:日历天|工作日|天|个月|年))")
BID_WARRANTY_RE = re.compile(r"(?:质保期|免费维保期|运维期)[：:为]?\s*(\d+(?:\.\d+)?\s*(?:年|个月|天))")
BID_PRICE_RE = re.compile(r"(?:投标总报价|投标总价|总报价)[：:为]?\s*(?:人民币)?\s*([0-9][0-9,]*(?:\.\d+)?\s*(?:万元|元))")
STAR_LINE_RE = re.compile(r"^\s*(?:[★▲]|(?:\d+(?:\.\d+)*|[一二三四五六七八九十]+)[、.\s]+.*?[★▲]).*")
CLAUSE_ID_RE = re.compile(r"(\d+(?:\.\d+){1,3})")


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def read_document_text(path: Path) -> str:
    """Read .txt, .md, or .docx text cleanly using only stdlib."""
    if path.suffix.lower() == ".docx":
        raw = path.read_bytes()
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            lines: List[str] = []
            for part_name in sorted(zf.namelist()):
                if part_name == "word/document.xml" or re.fullmatch(r"word/(?:header|footer)\d*\.xml", part_name):
                    root = ET.fromstring(zf.read(part_name))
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


def truncate_at_draft_note(text: str) -> List[str]:
    out: List[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if DRAFT_NOTE_RE.match(line):
            break
        out.append(line)
    return out


def _load_banned(path: Optional[Path]) -> List[str]:
    if not path or not path.is_file():
        return []
    words: List[str] = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            words.append(s)
    return words


def _extract_star_reqs(req_text: str) -> List[str]:
    reqs: List[str] = []
    for line in req_text.splitlines():
        s = line.strip()
        if "★" in s or "▲" in s:
            reqs.append(s)
    return reqs


def _is_star_covered(req_line: str, bid_text: str) -> bool:
    """Check if a mandatory ★/▲ requirement is referenced or substantively echoed in bid text."""
    cid = CLAUSE_ID_RE.search(req_line)
    if cid and cid.group(1) in bid_text:
        return True
    cleaned = re.sub(r"[★▲\d.\-、：:（）()，。；\s]", " ", req_line)
    tokens = [tok for tok in cleaned.split() if len(tok) >= 2]
    if not tokens:
        return False
    # Split long Chinese clauses into 3-char overlapping shingles if needed
    hits = 0
    for tok in tokens:
        if tok in bid_text:
            hits += 1
        elif len(tok) >= 6:
            shingles = [tok[i : i + 3] for i in range(0, len(tok) - 2, 2)]
            if any(sh in bid_text for sh in shingles):
                hits += 1
    return hits >= max(1, min(2, len(tokens)))


def lint_text(
    text: str,
    *,
    mode: str = "gongwen",
    req_text: Optional[str] = None,
    banned_words: Optional[Sequence[str]] = None,
) -> Dict[str, object]:
    """Run lint checks on text and return structured issue dict."""
    lines = truncate_at_draft_note(text)
    body = "\n".join(lines)
    issues: List[Dict[str, object]] = []

    def add(code: str, level: str, line_no: int, message: str, excerpt: str) -> None:
        issues.append({
            "id": code,
            "level": level,
            "line": line_no,
            "message": message,
            "excerpt": excerpt[:40],
        })

    # Common checks: Secrecy, AI clichés, Defensive phrasing, Custom banned words
    for idx, ln in enumerate(lines, start=1):
        s = ln.strip()
        if not s:
            continue
        for code, lvl, pat in SECRECY_PATTERNS:
            m = pat.search(s)
            if m:
                add(code, lvl, idx, f"检测到涉密或内部标识“{m.group(0)}”，请立即核查是否允许进入当前环境", s)
        for phrase in DEFENSIVE_PHRASES:
            if phrase in s:
                add("DEF-001", "P1", idx, f"存在防御性或推责表述“{phrase}”", s)
        for bw in (banned_words or ()):
            if bw in s:
                add("BAN-001", "P1", idx, f"命中自定义禁用词“{bw}”", s)

    ai_hits = []
    for idx, ln in enumerate(lines, start=1):
        for w in AI_CLICHES:
            if w in ln:
                ai_hits.append((idx, w, ln.strip()))
    for idx, w, ex in ai_hits:
        add("AI-001", "P1", idx, f"存在高频 AI 套话“{w}”，建议替换为具体动作与事实", ex)

    if mode == "gongwen":
        seen_h1 = False
        seen_h2 = False
        for idx, ln in enumerate(lines, start=1):
            s = ln.strip()
            if not s:
                continue
            if BAD_DOCNO_RE.search(s):
                add("FMT-DOCNO", "P0", idx, "发文字号年份应使用六角括号〔〕且序号不加“第”字（如〔2026〕12号）", s)
            if MIXED_PUNCT_RE.search(s) and not s.startswith("|"):
                add("FMT-PUNCT", "P1", idx, "中文语境混用半角标点，请改为全角标点", s)
            if H1_RE.match(s):
                seen_h1 = True
                seen_h2 = False
            elif H2_RE.match(s):
                if not seen_h1:
                    add("FMT-HIER", "P1", idx, "二级标题“（一）”前缺少一级标题“一、”，存在跳级", s)
                seen_h2 = True
            elif H3_RE.match(s) and not (seen_h1 or seen_h2):
                add("FMT-HIER", "P1", idx, "三级标题“1.”前缺少上级层次标题，存在跳级", s)
            if idx >= len(lines) - 2 and ISO_SIGNOFF_DATE_RE.match(s):
                add("FMT-DATE", "P2", idx, "落款成文日期应写为“YYYY年M月D日”中文形式", s)
    elif mode == "bid":
        codes = set()
        durations = set()
        warranties = set()
        prices = set()
        for idx, ln in enumerate(lines, start=1):
            s = ln.strip()
            if not s:
                continue
            m_ph = BID_PLACEHOLDER_RE.search(s)
            if m_ph:
                add("BID-PLACEHOLDER", "P0", idx, f"存在未补齐占位符“{m_ph.group(0)}”", s)
            m_ex = BID_EXAGGERATE_RE.search(s)
            if m_ex:
                add("BID-EXAGGERATE", "P1", idx, f"存在难以举证的绝对化承诺“{m_ex.group(0)}”，有废标或履约风险", s)
            for m in BID_CODE_RE.finditer(s):
                codes.add(m.group(1).strip())
            for m in BID_DURATION_RE.finditer(s):
                durations.add(re.sub(r"\s+", "", m.group(1)))
            for m in BID_WARRANTY_RE.finditer(s):
                warranties.add(re.sub(r"\s+", "", m.group(1)))
            for m in BID_PRICE_RE.finditer(s):
                prices.add(re.sub(r"[\s,]", "", m.group(1)))

        if len(codes) > 1:
            add("BID-CONSISTENCY", "P0", 0, f"全篇项目编号存在多套口径：{', '.join(sorted(codes))}", "")
        if len(durations) > 1:
            add("BID-CONSISTENCY", "P0", 0, f"全篇工期/交付周期存在冲突：{', '.join(sorted(durations))}", "")
        if len(warranties) > 1:
            add("BID-CONSISTENCY", "P0", 0, f"全篇质保/维保期存在冲突：{', '.join(sorted(warranties))}", "")
        if len(prices) > 1:
            add("BID-CONSISTENCY", "P0", 0, f"全篇投标总报价存在冲突：{', '.join(sorted(prices))}", "")

        if req_text:
            for r_idx, req_line in enumerate(_extract_star_reqs(req_text), start=1):
                if not _is_star_covered(req_line, body):
                    add("BID-STAR-REQ", "P0", 0, f"招标实质性条款（第{r_idx}条 ★/▲）未在投标正文中检出明确响应", req_line)

    summary = {
        "P0": sum(1 for i in issues if i["level"] == "P0"),
        "P1": sum(1 for i in issues if i["level"] == "P1"),
        "P2": sum(1 for i in issues if i["level"] == "P2"),
    }
    return {"mode": mode, "summary": summary, "issues": issues}


def main(argv: Optional[Sequence[str]] = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(description="公文与标书双轨机检脚本（纯标准库）")
    parser.add_argument("file", type=Path, help="待检查文件（.txt / .md / .docx）")
    parser.add_argument("--mode", choices=("gongwen", "bid"), default="gongwen", help="检查模式：gongwen 或 bid")
    parser.add_argument("--req", type=Path, help="标书模式可选：招标需求文件（用于核对 ★/▲ 实质性条款）")
    parser.add_argument("--banned", type=Path, help="自定义禁用词表文件路径")
    parser.add_argument("--strict", action="store_true", help="存在 P0 问题时返回退出码 1")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式结果")
    args = parser.parse_args(argv)

    if not args.file.is_file():
        print(f"错误：找不到文件 {args.file}", file=sys.stderr)
        return 2
    req_text = args.req.read_text(encoding="utf-8-sig") if (args.req and args.req.is_file()) else None
    banned = _load_banned(args.banned)
    text = read_document_text(args.file)
    report = lint_text(text, mode=args.mode, req_text=req_text, banned_words=banned)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        s = report["summary"]
        print(f"机检完成（模式：{report['mode']}）：P0 {s['P0']} 项，P1 {s['P1']} 项，P2 {s['P2']} 项")
        for it in report["issues"]:
            loc = f"第{it['line']}行" if it["line"] else "全文"
            print(f"  [{it['level']}][{it['id']}] {loc}：{it['message']}" + (f"（{it['excerpt']}）" if it["excerpt"] else ""))

    if args.strict and report["summary"]["P0"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
