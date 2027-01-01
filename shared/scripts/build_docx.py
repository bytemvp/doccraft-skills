#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Zero-dependency, zero-trace OOXML (.docx) generator using only Python stdlib.

Supports:
  - Official document layouts (GB/T 9704-2012): 红头, 白头, 材料, 纪要, 信函
  - Bidding document layout: 标书 (with optional --cover, multi-level headings, tables)

Zero-trace guarantees:
  - Does NOT write docProps/core.xml, docProps/app.xml, docProps/custom.xml, or customXml/.
  - Does NOT write w:tblCaption, w:rsid*, w:vanish, w:webHidden, or XML comments.
  - Uses ONLY Word native standard style IDs (Normal, Title, Subtitle, Heading1..Heading4).
  - Strips zero-width characters and invalid XML control characters prior to output.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape as xml_escape

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
ZIP_DATE = (2020, 1, 1, 0, 0, 0)

FONT_PRESETS: Dict[str, Dict[str, str]] = {
    "standard": {
        "body": "仿宋_GB2312",
        "title": "方正小标宋简体",
        "h1": "黑体",
        "h2": "楷体_GB2312",
        "h3": "仿宋_GB2312",
        "page_num": "宋体",
        "table": "仿宋_GB2312",
    },
    "fangzheng-gbk": {
        "body": "方正仿宋_GBK",
        "title": "方正小标宋_GBK",
        "h1": "方正黑体_GBK",
        "h2": "方正楷体_GBK",
        "h3": "方正仿宋_GBK",
        "page_num": "方正书宋_GBK",
        "table": "方正仿宋_GBK",
    },
    "bid-song": {
        "body": "宋体",
        "title": "黑体",
        "h1": "黑体",
        "h2": "黑体",
        "h3": "宋体",
        "page_num": "宋体",
        "table": "宋体",
    },
    "bid-yahei": {
        "body": "微软雅黑",
        "title": "微软雅黑",
        "h1": "微软雅黑",
        "h2": "微软雅黑",
        "h3": "微软雅黑",
        "page_num": "微软雅黑",
        "table": "微软雅黑",
    },
}

LAYOUT_ALIASES: Dict[str, str] = {
    "红头": "红头",
    "文件": "红头",
    "红头文件": "红头",
    "白头": "白头",
    "白头文件": "白头",
    "材料": "材料",
    "工作材料": "材料",
    "综合材料": "材料",
    "纪要": "纪要",
    "会议纪要": "纪要",
    "信函": "信函",
    "函": "信函",
    "标书": "标书",
    "投标文件": "标书",
}

ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
DRAFT_NOTE_RE = re.compile(r"^\s*(?:#{1,6}\s*|\*{2})?【起草说明】(?:\*{2})?\s*$")

PIPE_ROW_RE = re.compile(r"^\s*\|(.+)\|\s*$")
PIPE_SEP_RE = re.compile(r"^\s*\|[\s:\-|]+\|\s*$")
MD_ATX_RE = re.compile(r"^\s*(#{1,6})\s+(.*?)\s*#*\s*$")
MD_BOLD_RE = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")

H1_RE = re.compile(r"^[一二三四五六七八九十百]+[、]\s*\S")
H2_RE = re.compile(r"^（[一二三四五六七八九十百]+）\s*\S")
H3_RE = re.compile(r"^\d{1,2}\.\s*\S")
H4_RE = re.compile(r"^（\d{1,2}）\s*\S")
DATE_RE = re.compile(r"^(?:19|20)\d{2}年\d{1,2}月\d{1,2}日$")
RECIPIENT_RE = re.compile(r"^[^\s。！？；]{2,40}[：:]$")
ATTACH_RE = re.compile(r"^附件[：:]\s*\S")
ATTEND_RE = re.compile(r"^(?:出席|列席|请假)[：:]")
DOCNO_RE = re.compile(r"^.{1,15}[〔\[【(](?:19|20)\d{2}[〕\]】)]\s*(?:第?\d{1,4}号|第\d{1,4}期)$")

BID_H1_RE = re.compile(r"^(?:第[一二三四五六七八九十百]+章\s+\S|\d{1,2}\s+[^\d.])")
BID_H2_RE = re.compile(r"^\d{1,2}\.\d{1,2}\s+\S")
BID_H3_RE = re.compile(r"^\d{1,2}\.\d{1,2}\.\d{1,2}\s+\S")


def setup_console() -> None:
    """Configure UTF-8 console streams safely on Windows."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def strip_hidden_chars(text: str) -> str:
    """Remove zero-width markers and illegal XML control characters."""
    cleaned = ZERO_WIDTH_RE.sub("", text)
    return CTRL_CHARS_RE.sub("", cleaned)


def read_body_text(text: str) -> List[str]:
    """Read document lines and stop at standalone 【起草说明】 marker."""
    cleaned = strip_hidden_chars(text).replace("\r\n", "\n").replace("\r", "\n")
    out: List[str] = []
    for line in cleaned.split("\n"):
        if DRAFT_NOTE_RE.match(line):
            break
        out.append(line)
    return out


def _mm_to_twips(mm: float) -> int:
    return int(round(mm * 1440.0 / 25.4))


def _pt_to_twips(pt: float) -> int:
    return int(round(pt * 20.0))


def _char_width(text: str) -> float:
    w = 0.0
    for ch in text:
        w += 1.0 if unicodedata.east_asian_width(ch) in ("W", "F") else 0.5
    return w


def _rpr_xml(font: str, size_pt: float, *, bold: bool = False, color: Optional[str] = None) -> str:
    ef = xml_escape(font, {'"': "&quot;"})
    half = int(round(size_pt * 2))
    parts = [f'<w:rFonts w:ascii="{ef}" w:hAnsi="{ef}" w:eastAsia="{ef}" w:cs="{ef}" w:hint="eastAsia"/>']
    if bold:
        parts.append("<w:b/><w:bCs/>")
    if color:
        parts.append(f'<w:color w:val="{xml_escape(color)}"/>')
    parts.append(f'<w:sz w:val="{half}"/><w:szCs w:val="{half}"/>')
    return "<w:rPr>" + "".join(parts) + "</w:rPr>"


def _run_xml(text: str, font: str, size_pt: float, *, bold: bool = False, color: Optional[str] = None) -> str:
    rpr = _rpr_xml(font, size_pt, bold=bold, color=color)
    esc = xml_escape(strip_hidden_chars(text))
    preserve = ' xml:space="preserve"' if (esc.startswith(" ") or esc.endswith(" ") or "  " in esc) else ""
    return f"<w:r>{rpr}<w:t{preserve}>{esc}</w:t></w:r>"


def _ppr_xml(
    *,
    style_id: Optional[str] = None,
    keep_next: bool = False,
    keep_lines: bool = False,
    page_break_before: bool = False,
    border_top: Optional[Tuple[int, str, int]] = None,
    border_bottom: Optional[Tuple[int, str, int]] = None,
    tabs_right_twips: Optional[int] = None,
    snap_to_grid: Optional[bool] = None,
    line_exact_pt: Optional[float] = None,
    line_mult: Optional[float] = None,
    before_pt: float = 0.0,
    after_pt: float = 0.0,
    first_line_chars: Optional[float] = None,
    hanging_chars: Optional[float] = None,
    left_chars: Optional[float] = None,
    right_chars: Optional[float] = None,
    char_pt: float = 16.0,
    write_chars_attr: bool = True,
    align: str = "both",
    outline_lvl: Optional[int] = None,
) -> str:
    """Build <w:pPr> strictly following OOXML schema element ordering."""
    parts: List[str] = []
    if style_id:
        parts.append(f'<w:pStyle w:val="{xml_escape(style_id)}"/>')
    if keep_next:
        parts.append("<w:keepNext/>")
    if keep_lines:
        parts.append("<w:keepLines/>")
    if page_break_before:
        parts.append("<w:pageBreakBefore/>")
    if border_top or border_bottom:
        bdr = ["<w:pBdr>"]
        if border_top:
            sz, col, sp = border_top
            bdr.append(f'<w:top w:val="single" w:sz="{sz}" w:space="{sp}" w:color="{col}"/>')
        if border_bottom:
            sz, col, sp = border_bottom
            bdr.append(f'<w:bottom w:val="single" w:sz="{sz}" w:space="{sp}" w:color="{col}"/>')
        bdr.append("</w:pBdr>")
        parts.append("".join(bdr))
    if tabs_right_twips is not None:
        parts.append(f'<w:tabs><w:tab w:val="right" w:pos="{tabs_right_twips}"/></w:tabs>')
    if snap_to_grid is False:
        parts.append('<w:snapToGrid w:val="0"/>')

    before_tw = _pt_to_twips(before_pt)
    after_tw = _pt_to_twips(after_pt)
    if line_exact_pt is not None:
        line_tw = _pt_to_twips(line_exact_pt)
        parts.append(f'<w:spacing w:before="{before_tw}" w:after="{after_tw}" w:line="{line_tw}" w:lineRule="exact"/>')
    elif line_mult is not None:
        line_tw = int(round(240 * line_mult))
        parts.append(f'<w:spacing w:before="{before_tw}" w:after="{after_tw}" w:line="{line_tw}" w:lineRule="auto"/>')
    elif before_pt or after_pt:
        parts.append(f'<w:spacing w:before="{before_tw}" w:after="{after_tw}"/>')

    unit = char_pt * 20.0
    if any(v is not None for v in (first_line_chars, hanging_chars, left_chars, right_chars)):
        lc = left_chars or 0.0
        rc = right_chars or 0.0
        attrs = [f'w:left="{int(round(lc * unit))}"', f'w:right="{int(round(rc * unit))}"']
        if hanging_chars and hanging_chars > 0:
            attrs.append(f'w:hanging="{int(round(hanging_chars * unit))}"')
        elif first_line_chars and first_line_chars > 0:
            attrs.append(f'w:firstLine="{int(round(first_line_chars * unit))}"')
        else:
            attrs.append('w:firstLine="0"')
        if write_chars_attr and not (hanging_chars and hanging_chars > 0):
            attrs.append(f'w:leftChars="{int(round(lc * 100))}"')
            attrs.append(f'w:rightChars="{int(round(rc * 100))}"')
            if first_line_chars is not None:
                attrs.append(f'w:firstLineChars="{int(round(first_line_chars * 100))}"')
        parts.append("<w:ind " + " ".join(attrs) + "/>")

    jc_val = {"left": "left", "center": "center", "right": "right", "justify": "both", "both": "both"}[align]
    parts.append(f'<w:jc w:val="{jc_val}"/>')
    if outline_lvl is not None:
        parts.append(f'<w:outlineLvl w:val="{outline_lvl}"/>')
    return "<w:pPr>" + "".join(parts) + "</w:pPr>"


@dataclass
class TableData:
    header: List[str]
    rows: List[List[str]]
    aligns: List[str]


def _split_pipe_row(line: str) -> List[str]:
    m = PIPE_ROW_RE.match(line)
    if not m:
        return []
    return [c.strip() for c in m.group(1).split("|")]


def _parse_pipe_aligns(line: str, ncols: int) -> List[str]:
    cells = _split_pipe_row(line)
    out: List[str] = []
    for c in cells[:ncols]:
        s = c.replace(" ", "")
        if s.startswith(":") and s.endswith(":"):
            out.append("center")
        elif s.endswith(":"):
            out.append("right")
        else:
            out.append("left")
    while len(out) < ncols:
        out.append("left")
    return out


def _extract_blocks(lines: Sequence[str]) -> List[Tuple[str, object]]:
    """Split lines into ('line', str) or ('table', TableData)."""
    blocks: List[Tuple[str, object]] = []
    i = 0
    n = len(lines)
    while i < n:
        ln = lines[i]
        if PIPE_ROW_RE.match(ln) and i + 1 < n and PIPE_SEP_RE.match(lines[i + 1]):
            header = _split_pipe_row(ln)
            aligns = _parse_pipe_aligns(lines[i + 1], len(header))
            rows: List[List[str]] = []
            j = i + 2
            while j < n and PIPE_ROW_RE.match(lines[j]):
                if PIPE_SEP_RE.match(lines[j]):
                    j += 1
                    continue
                row = _split_pipe_row(lines[j])
                if len(row) < len(header):
                    row.extend([""] * (len(header) - len(row)))
                rows.append(row[: len(header)])
                j += 1
            blocks.append(("table", TableData(header=header, rows=rows, aligns=aligns)))
            i = j
            continue
        blocks.append(("line", ln))
        i += 1
    return blocks


def _build_table_xml(
    tb: TableData,
    total_twips: int,
    font: str,
    size_pt: float,
    *,
    header_shade: Optional[str] = None,
    header_bold: bool = True,
    repeat_header: bool = True,
    line_exact_pt: Optional[float] = None,
    line_mult: Optional[float] = 1.25,
) -> str:
    ncols = max(1, len(tb.header))
    weights = []
    for c in range(ncols):
        col_texts = [tb.header[c]] + [r[c] for r in tb.rows if c < len(r)]
        longest = max((_char_width(t) for t in col_texts), default=2.0)
        weights.append(min(max(longest, 2.0), 18.0))
    total_w = sum(weights) or 1.0
    col_widths = [int(total_twips * w / total_w) for w in weights]
    col_widths[-1] += total_twips - sum(col_widths)

    tbl_borders = (
        "<w:tblBorders>"
        '<w:top w:val="single" w:sz="6" w:space="0" w:color="000000"/>'
        '<w:left w:val="single" w:sz="6" w:space="0" w:color="000000"/>'
        '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="000000"/>'
        '<w:right w:val="single" w:sz="6" w:space="0" w:color="000000"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        "</w:tblBorders>"
    )
    tbl_pr = (
        "<w:tblPr>"
        f'<w:tblW w:w="{total_twips}" w:type="dxa"/>'
        '<w:jc w:val="center"/>'
        f"{tbl_borders}"
        '<w:tblLayout w:type="fixed"/>'
        '<w:tblCellMar>'
        '<w:top w:w="60" w:type="dxa"/><w:left w:w="100" w:type="dxa"/>'
        '<w:bottom w:w="60" w:type="dxa"/><w:right w:w="100" w:type="dxa"/>'
        "</w:tblCellMar>"
        "</w:tblPr>"
    )
    grid_cols = "".join(f'<w:gridCol w:w="{w}"/>' for w in col_widths)
    tbl_grid = f"<w:tblGrid>{grid_cols}</w:tblGrid>"

    rows_xml: List[str] = []
    all_rows = [tb.header] + tb.rows
    for r_idx, row in enumerate(all_rows):
        is_head = r_idx == 0
        tr_pr_parts = ["<w:cantSplit/>"]
        if is_head and repeat_header:
            tr_pr_parts.append("<w:tblHeader/>")
        tr_pr = "<w:trPr>" + "".join(tr_pr_parts) + "</w:trPr>"
        cells_xml: List[str] = []
        for c_idx in range(ncols):
            val = row[c_idx] if c_idx < len(row) else ""
            shd = f'<w:shd w:val="clear" w:color="auto" w:fill="{header_shade}"/>' if (is_head and header_shade) else ""
            tc_pr = (
                "<w:tcPr>"
                f'<w:tcW w:w="{col_widths[c_idx]}" w:type="dxa"/>'
                f"{shd}"
                '<w:vAlign w:val="center"/>'
                "</w:tcPr>"
            )
            align = "center" if is_head else (tb.aligns[c_idx] if c_idx < len(tb.aligns) else "left")
            p_pr = _ppr_xml(
                align=align,
                line_exact_pt=line_exact_pt,
                line_mult=None if line_exact_pt is not None else line_mult,
                snap_to_grid=False,
            )
            parts = val.split("<br>") if "<br>" in val else val.split("\n")
            runs: List[str] = []
            for p_i, part in enumerate(parts):
                runs.append(_run_xml(part.strip(), font, size_pt, bold=(is_head and header_bold)))
                if p_i < len(parts) - 1:
                    runs.append("<w:r><w:br/></w:r>")
            cells_xml.append(f"<w:tc>{tc_pr}<w:p>{p_pr}{''.join(runs)}</w:p></w:tc>")
        rows_xml.append(f"<w:tr>{tr_pr}{''.join(cells_xml)}</w:tr>")
    return f"<w:tbl>{tbl_pr}{tbl_grid}{''.join(rows_xml)}</w:tbl>"


def _styles_xml(fonts: Dict[str, str], is_bid: bool) -> str:
    """Emit ONLY standard Word style IDs: Normal, Title, Subtitle, Heading1..Heading4."""
    if is_bid:
        body_sz = 12.0
        line_mult = 1.5
        body_ppr = _ppr_xml(align="both", line_mult=line_mult, after_pt=3.0)
        title_ppr = _ppr_xml(align="center", line_mult=1.3, before_pt=6.0, after_pt=12.0)
        sub_ppr = _ppr_xml(align="center", line_mult=1.3, after_pt=10.0)
        h1_ppr = _ppr_xml(align="left", line_mult=1.4, before_pt=12.0, after_pt=6.0, keep_next=True, outline_lvl=0)
        h2_ppr = _ppr_xml(align="left", line_mult=1.4, before_pt=8.0, after_pt=4.0, keep_next=True, outline_lvl=1)
        h3_ppr = _ppr_xml(align="left", line_mult=1.4, before_pt=4.0, after_pt=2.0, keep_next=True, outline_lvl=2)
        h4_ppr = _ppr_xml(align="left", line_mult=1.4, before_pt=2.0, after_pt=2.0, outline_lvl=3)
        h1_sz, h2_sz, h3_sz = 16.0, 14.0, 12.0
        h_bold = True
    else:
        body_sz = 16.0
        line_pt = 28.9
        body_ppr = _ppr_xml(align="both", line_exact_pt=line_pt, first_line_chars=2.0, char_pt=16.0)
        title_ppr = _ppr_xml(align="center", line_exact_pt=line_pt, snap_to_grid=False)
        sub_ppr = _ppr_xml(align="center", line_exact_pt=line_pt)
        h1_ppr = _ppr_xml(align="both", line_exact_pt=line_pt, first_line_chars=2.0, char_pt=16.0, keep_next=True, outline_lvl=0)
        h2_ppr = _ppr_xml(align="both", line_exact_pt=line_pt, first_line_chars=2.0, char_pt=16.0, keep_next=True, outline_lvl=1)
        h3_ppr = _ppr_xml(align="both", line_exact_pt=line_pt, first_line_chars=2.0, char_pt=16.0, outline_lvl=2)
        h4_ppr = _ppr_xml(align="both", line_exact_pt=line_pt, first_line_chars=2.0, char_pt=16.0, outline_lvl=3)
        h1_sz, h2_sz, h3_sz = 16.0, 16.0, 16.0
        h_bold = False

    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<w:styles xmlns:w="{W_NS}">'
        "<w:docDefaults><w:rPrDefault>"
        f"{_rpr_xml(fonts['body'], body_sz)}"
        "</w:rPrDefault><w:pPrDefault/></w:docDefaults>"
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/><w:qFormat/>'
        f"{body_ppr}{_rpr_xml(fonts['body'], body_sz)}"
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Title">'
        '<w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:qFormat/>'
        f"{title_ppr}{_rpr_xml(fonts['title'], 22.0, bold=is_bid)}"
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Subtitle">'
        '<w:name w:val="Subtitle"/><w:basedOn w:val="Normal"/><w:qFormat/>'
        f"{sub_ppr}{_rpr_xml(fonts['h2'], 16.0 if not is_bid else 14.0)}"
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading1">'
        '<w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:qFormat/>'
        f"{h1_ppr}{_rpr_xml(fonts['h1'], h1_sz, bold=h_bold)}"
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading2">'
        '<w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:qFormat/>'
        f"{h2_ppr}{_rpr_xml(fonts['h2'], h2_sz, bold=h_bold)}"
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading3">'
        '<w:name w:val="heading 3"/><w:basedOn w:val="Normal"/><w:qFormat/>'
        f"{h3_ppr}{_rpr_xml(fonts['h3'], h3_sz, bold=h_bold)}"
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading4">'
        '<w:name w:val="heading 4"/><w:basedOn w:val="Normal"/><w:qFormat/>'
        f"{h4_ppr}{_rpr_xml(fonts['body'], body_sz)}"
        "</w:style>"
        "</w:styles>\n"
    )


def _settings_xml(even_and_odd: bool) -> str:
    even_tag = "<w:evenAndOddHeaders/>" if even_and_odd else ""
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<w:settings xmlns:w="{W_NS}">'
        f"{even_tag}"
        '<w:compat><w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat>'
        "</w:settings>\n"
    )


def _footer_page_xml(font: str, size_pt: float, *, align: str, dash: bool, side_chars: float = 0.0, after_pt: float = 0.0) -> str:
    ppr = _ppr_xml(
        align=align,
        line_mult=1.0,
        after_pt=after_pt,
        left_chars=side_chars if align == "left" else 0.0,
        right_chars=side_chars if align == "right" else 0.0,
        char_pt=size_pt,
        write_chars_attr=False,
        snap_to_grid=False,
    )
    rpr = _rpr_xml(font, size_pt)
    prefix = _run_xml("— ", font, size_pt) if dash else _run_xml("第 ", font, size_pt)
    suffix = _run_xml(" —", font, size_pt) if dash else _run_xml(" 页", font, size_pt)
    runs = (
        prefix
        + f'<w:r>{rpr}<w:fldChar w:fldCharType="begin"/></w:r>'
        + f'<w:r>{rpr}<w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
        + f'<w:r>{rpr}<w:fldChar w:fldCharType="separate"/></w:r>'
        + _run_xml("1", font, size_pt)
        + f'<w:r>{rpr}<w:fldChar w:fldCharType="end"/></w:r>'
        + suffix
    )
    return f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:ftr xmlns:w="{W_NS}"><w:p>{ppr}{runs}</w:p></w:ftr>\n'


def _blank_footer_xml() -> str:
    return f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:ftr xmlns:w="{W_NS}"><w:p/></w:ftr>\n'


def _bid_header_xml(text: str, font: str) -> str:
    ppr = _ppr_xml(align="right", line_mult=1.0, border_bottom=(4, "999999", 4), snap_to_grid=False)
    run = _run_xml(text, font, 9.0, color="555555")
    return f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:hdr xmlns:w="{W_NS}"><w:p>{ppr}{run}</w:p></w:hdr>\n'


def _letter_header_xml(issuer: str, font: str) -> str:
    p1 = f"<w:p>{_ppr_xml(align='center', line_exact_pt=38.0, border_bottom=(18, 'FF0000', 4), snap_to_grid=False)}{_run_xml(issuer, font, 30.0, color='FF0000')}</w:p>"
    p2 = f"<w:p>{_ppr_xml(align='center', line_exact_pt=4.0, after_pt=12.0, border_bottom=(6, 'FF0000', 0), snap_to_grid=False)}</w:p>"
    return f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:hdr xmlns:w="{W_NS}">{p1}{p2}</w:hdr>\n'


def _letter_footer_xml() -> str:
    p1 = f"<w:p>{_ppr_xml(align='center', line_exact_pt=4.0, border_bottom=(6, 'FF0000', 0), snap_to_grid=False)}</w:p>"
    p2 = f"<w:p>{_ppr_xml(align='center', line_exact_pt=4.0, border_bottom=(18, 'FF0000', 0), snap_to_grid=False)}</w:p>"
    return f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:ftr xmlns:w="{W_NS}">{p1}{p2}</w:ftr>\n'


def _clean_md_inline(text: str) -> str:
    return MD_BOLD_RE.sub(r"\1", text).strip()


def _detect_layout(lines: Sequence[str], meta: dict, explicit: Optional[str]) -> str:
    if explicit:
        norm = LAYOUT_ALIASES.get(explicit.strip())
        if not norm:
            raise ValueError(f"不支持的版式：{explicit}（可选：红头、白头、材料、纪要、信函、标书）")
        return norm
    meta_lay = str(meta.get("版式") or meta.get("layout") or "").strip()
    if meta_lay:
        norm = LAYOUT_ALIASES.get(meta_lay)
        if not norm:
            raise ValueError(f"版式信息中不支持的版式：{meta_lay}")
        return norm
    nonempty = [ln.strip() for ln in lines if ln.strip()][:12]
    if any(BID_H2_RE.match(ln) or BID_H3_RE.match(ln) or MD_ATX_RE.match(ln) for ln in nonempty):
        return "标书"
    if meta.get("发文机关标志") or any(ln.endswith("文件") and len(ln) <= 30 for ln in nonempty[:2]):
        return "红头"
    if any(ln.endswith("纪要") and len(ln) <= 30 for ln in nonempty[:2]):
        return "纪要"
    return "白头"


def _gongwen_paragraphs(
    blocks: Sequence[Tuple[str, object]],
    layout: str,
    meta: dict,
    fonts: Dict[str, str],
) -> Tuple[List[str], Dict[str, object]]:
    line_pt = 28.9
    text_width_twips = _mm_to_twips(210 - 28 - 26)
    paras: List[str] = []
    warnings: List[str] = []

    def blank(n: int = 1) -> None:
        for _ in range(n):
            paras.append(f"<w:p>{_ppr_xml(align='both', line_exact_pt=line_pt)}</w:p>")

    # Extract header metadata & filter duplicate leading lines if present
    raw_lines_only = [b[1] for b in blocks if b[0] == "line"]
    issuer = str(meta.get("发文机关标志") or "").strip()
    docno = str(meta.get("发文字号") or "").strip()
    signer = str(meta.get("签发人") or "").strip()
    title_meta = str(meta.get("标题") or "").strip()

    skip_indices: set[int] = set()
    # Scan top few non-empty lines for implicit issuer/docno/title
    line_blocks = [(idx, val) for idx, (kind, val) in enumerate(blocks) if kind == "line" and str(val).strip()]
    title_text = title_meta
    if line_blocks:
        idx0, txt0 = line_blocks[0]
        t0 = _clean_md_inline(str(txt0))
        if layout in ("红头", "纪要") and (t0.endswith("文件") or t0.endswith("纪要")) and len(t0) <= 34:
            if not issuer:
                issuer = t0
            skip_indices.add(idx0)
        elif issuer and t0 == issuer:
            skip_indices.add(idx0)

    for idx, txt in line_blocks[:4]:
        if idx in skip_indices:
            continue
        t = _clean_md_inline(str(txt))
        if DOCNO_RE.match(t):
            if not docno:
                docno = t
            skip_indices.add(idx)
            break

    if not title_text:
        for idx, txt in line_blocks[:6]:
            if idx in skip_indices:
                continue
            t = _clean_md_inline(str(txt))
            if not (RECIPIENT_RE.match(t) or H1_RE.match(t) or H2_RE.match(t) or DATE_RE.match(t)):
                title_text = t
                skip_indices.add(idx)
                break
    else:
        for idx, txt in line_blocks[:6]:
            if idx not in skip_indices and _clean_md_inline(str(txt)) == title_text:
                skip_indices.add(idx)
                break

    # 版头
    if layout == "红头":
        if not issuer:
            issuer = "【待补：发文机关标志】"
            warnings.append("未提供发文机关标志，已留占位")
        paras.append(
            f"<w:p>{_ppr_xml(align='center', line_exact_pt=40.0, before_pt=20.0, snap_to_grid=False)}"
            f"{_run_xml(issuer, fonts['title'], 34.0, color='FF0000')}</w:p>"
        )
        blank(1)
        docno_str = docno or "【待补：发文字号】"
        if signer:
            ppr = _ppr_xml(
                align="left",
                left_chars=1.0,
                char_pt=16.0,
                line_exact_pt=line_pt,
                tabs_right_twips=text_width_twips - _pt_to_twips(16.0),
                border_bottom=(12, "FF0000", 10),
                snap_to_grid=False,
            )
            runs = (
                _run_xml(docno_str, fonts["body"], 16.0)
                + _run_xml("\t签发人：", fonts["body"], 16.0)
                + _run_xml(signer, fonts["h2"], 16.0)
            )
            paras.append(f"<w:p>{ppr}{runs}</w:p>")
        else:
            ppr = _ppr_xml(align="center", line_exact_pt=line_pt, border_bottom=(12, "FF0000", 10), snap_to_grid=False)
            paras.append(f"<w:p>{ppr}{_run_xml(docno_str, fonts['body'], 16.0)}</w:p>")
        blank(2)
    elif layout == "纪要":
        if not issuer and title_text.endswith("纪要"):
            issuer = title_text
            title_text = ""
        issuer_str = issuer or "【待补：纪要标志】"
        paras.append(
            f"<w:p>{_ppr_xml(align='center', line_exact_pt=40.0, before_pt=16.0, snap_to_grid=False)}"
            f"{_run_xml(issuer_str, fonts['title'], 32.0, color='FF0000')}</w:p>"
        )
        if docno:
            blank(1)
            ppr = _ppr_xml(align="center", line_exact_pt=line_pt, border_bottom=(12, "FF0000", 10), snap_to_grid=False)
            paras.append(f"<w:p>{ppr}{_run_xml(docno, fonts['body'], 16.0)}</w:p>")
        else:
            paras[-1] = (
                f"<w:p>{_ppr_xml(align='center', line_exact_pt=40.0, before_pt=16.0, border_bottom=(12, 'FF0000', 10), snap_to_grid=False)}"
                f"{_run_xml(issuer_str, fonts['title'], 32.0, color='FF0000')}</w:p>"
            )
        blank(2)
    elif layout == "信函":
        if not issuer:
            issuer = "【待补：发文机关标志】"
        if docno:
            paras.append(f"<w:p>{_ppr_xml(align='right', line_exact_pt=line_pt)}{_run_xml(docno, fonts['body'], 16.0)}</w:p>")
            blank(1)

    # 标题
    if title_text:
        paras.append(
            f"<w:p>{_ppr_xml(style_id='Title', align='center', line_exact_pt=line_pt, snap_to_grid=False)}"
            f"{_run_xml(title_text, fonts['title'], 22.0)}</w:p>"
        )
        blank(1)

    # 主送机关（若 meta 给定且正文首行不是同一内容）
    rec_meta = str(meta.get("主送机关") or "").strip()
    if rec_meta:
        rec_line = rec_meta if rec_meta.endswith(("：", ":")) else rec_meta + "："
        paras.append(f"<w:p>{_ppr_xml(align='left', line_exact_pt=line_pt)}{_run_xml(rec_line, fonts['body'], 16.0)}</w:p>")

    # 收集正文并识别尾部署名/日期
    body_blocks: List[Tuple[str, object]] = []
    for idx, (kind, val) in enumerate(blocks):
        if idx in skip_indices:
            continue
        if kind == "line":
            s = _clean_md_inline(str(val))
            if not s:
                continue
            if rec_meta and s.rstrip("：:") == rec_meta.rstrip("：:"):
                continue
            body_blocks.append(("line", s))
        else:
            body_blocks.append((kind, val))

    # Detect trailing signature + date (last 1-2 lines)
    sig_idx = -1
    date_idx = -1
    if body_blocks and body_blocks[-1][0] == "line" and DATE_RE.match(str(body_blocks[-1][1]).replace(" ", "")):
        date_idx = len(body_blocks) - 1
        if len(body_blocks) >= 2 and body_blocks[-2][0] == "line":
            cand = str(body_blocks[-2][1])
            if len(cand) <= 30 and not cand.endswith(("。", "！", "？", "；")) and not ATTACH_RE.match(cand):
                sig_idx = len(body_blocks) - 2

    for b_idx, (kind, val) in enumerate(body_blocks):
        if kind == "table":
            assert isinstance(val, TableData)
            paras.append(
                _build_table_xml(
                    val,
                    text_width_twips,
                    fonts["table"],
                    14.0,
                    header_shade="F2F2F2",
                    header_bold=True,
                    repeat_header=True,
                    line_exact_pt=22.0,
                )
            )
            continue

        t = str(val)
        if b_idx == sig_idx:
            blank(1)
            paras.append(
                f"<w:p>{_ppr_xml(align='right', line_exact_pt=line_pt, right_chars=2.0, char_pt=16.0, keep_lines=True)}"
                f"{_run_xml(t, fonts['body'], 16.0)}</w:p>"
            )
            continue
        if b_idx == date_idx:
            if sig_idx < 0:
                blank(1)
            paras.append(
                f"<w:p>{_ppr_xml(align='right', line_exact_pt=line_pt, right_chars=2.0, char_pt=16.0, keep_lines=True)}"
                f"{_run_xml(t, fonts['body'], 16.0)}</w:p>"
            )
            continue
        if b_idx == 0 and not rec_meta and RECIPIENT_RE.match(t) and not ATTEND_RE.match(t):
            paras.append(f"<w:p>{_ppr_xml(align='left', line_exact_pt=line_pt)}{_run_xml(t, fonts['body'], 16.0)}</w:p>")
            continue
        if ATTACH_RE.match(t):
            blank(1)
            paras.append(
                f"<w:p>{_ppr_xml(align='both', line_exact_pt=line_pt, left_chars=5.0, hanging_chars=3.0, char_pt=16.0)}"
                f"{_run_xml(t, fonts['body'], 16.0)}</w:p>"
            )
            continue
        if ATTEND_RE.match(t):
            paras.append(
                f"<w:p>{_ppr_xml(align='both', line_exact_pt=line_pt, left_chars=5.0, hanging_chars=3.0, char_pt=16.0)}"
                f"{_run_xml(t, fonts['body'], 16.0)}</w:p>"
            )
            continue
        if H1_RE.match(t):
            paras.append(
                f"<w:p>{_ppr_xml(style_id='Heading1', align='both', line_exact_pt=line_pt, first_line_chars=2.0, char_pt=16.0, keep_next=True, outline_lvl=0)}"
                f"{_run_xml(t, fonts['h1'], 16.0)}</w:p>"
            )
            continue
        if H2_RE.match(t):
            ppr = _ppr_xml(style_id="Heading2", align="both", line_exact_pt=line_pt, first_line_chars=2.0, char_pt=16.0, outline_lvl=1)
            if "。" in t and not t.endswith("。"):
                cut = t.index("。") + 1
                runs = _run_xml(t[:cut], fonts["h2"], 16.0) + _run_xml(t[cut:], fonts["body"], 16.0)
            else:
                runs = _run_xml(t, fonts["h2"], 16.0)
            paras.append(f"<w:p>{ppr}{runs}</w:p>")
            continue
        if H3_RE.match(t):
            paras.append(
                f"<w:p>{_ppr_xml(style_id='Heading3', align='both', line_exact_pt=line_pt, first_line_chars=2.0, char_pt=16.0, outline_lvl=2)}"
                f"{_run_xml(t, fonts['h3'], 16.0)}</w:p>"
            )
            continue
        if H4_RE.match(t):
            paras.append(
                f"<w:p>{_ppr_xml(style_id='Heading4', align='both', line_exact_pt=line_pt, first_line_chars=2.0, char_pt=16.0, outline_lvl=3)}"
                f"{_run_xml(t, fonts['body'], 16.0)}</w:p>"
            )
            continue
        paras.append(
            f"<w:p>{_ppr_xml(style_id='Normal', align='both', line_exact_pt=line_pt, first_line_chars=2.0, char_pt=16.0)}"
            f"{_run_xml(t, fonts['body'], 16.0)}</w:p>"
        )

    # 版记（抄送 / 印发机关 / 印发日期）
    cc = meta.get("抄送")
    print_org = str(meta.get("印发机关") or "").strip()
    print_date = str(meta.get("印发日期") or "").strip()
    if layout != "材料" and (cc or print_org or print_date):
        blank(1)
        if cc:
            cc_str = "，".join(cc) if isinstance(cc, list) else str(cc).strip()
            if not cc_str.startswith("抄送"):
                cc_str = "抄送：" + cc_str
            if not cc_str.endswith("。"):
                cc_str += "。"
            ppr = _ppr_xml(
                align="left",
                line_exact_pt=24.0,
                left_chars=1.0,
                char_pt=14.0,
                write_chars_attr=False,
                snap_to_grid=False,
                border_top=(12, "000000", 4),
                border_bottom=(6, "000000", 4),
            )
            paras.append(f"<w:p>{ppr}{_run_xml(cc_str, fonts['body'], 14.0)}</w:p>")
        if print_org or print_date:
            ppr = _ppr_xml(
                align="left",
                line_exact_pt=24.0,
                left_chars=1.0,
                char_pt=14.0,
                write_chars_attr=False,
                snap_to_grid=False,
                tabs_right_twips=text_width_twips - _pt_to_twips(14.0),
                border_top=(12, "000000", 4) if not cc else None,
                border_bottom=(12, "000000", 4),
            )
            text_p = f"{print_org}\t{print_date}印发" if print_date else print_org
            paras.append(f"<w:p>{ppr}{_run_xml(text_p, fonts['body'], 14.0)}</w:p>")

    return paras, {"layout": layout, "title": title_text, "issuer": issuer, "warnings": warnings}


def _bid_paragraphs(
    blocks: Sequence[Tuple[str, object]],
    meta: dict,
    fonts: Dict[str, str],
    cover: bool,
) -> Tuple[List[str], Dict[str, object]]:
    text_width_twips = _mm_to_twips(210 - 28 - 26)
    paras: List[str] = []
    title_text = str(meta.get("项目名称") or meta.get("标题") or "").strip()
    proj_code = str(meta.get("项目编号") or "").strip()
    bidder = str(meta.get("投标人") or "").strip()
    bid_date = str(meta.get("日期") or meta.get("投标日期") or "").strip()

    if cover:
        proj_display = title_text or "【待补：项目名称】"
        paras.append(
            f"<w:p>{_ppr_xml(align='center', line_mult=1.4, before_pt=60.0, after_pt=16.0)}"
            f"{_run_xml(proj_display, fonts['title'], 24.0, bold=True)}</w:p>"
        )
        paras.append(
            f"<w:p>{_ppr_xml(align='center', line_mult=1.4, after_pt=36.0)}"
            f"{_run_xml('投标文件（技术/商务响应文件）', fonts['title'], 20.0, bold=True)}</w:p>"
        )
        if proj_code:
            paras.append(
                f"<w:p>{_ppr_xml(align='center', line_mult=1.5, after_pt=48.0)}"
                f"{_run_xml(f'项目编号：{proj_code}', fonts['body'], 14.0)}</w:p>"
            )
        paras.append(
            f"<w:p>{_ppr_xml(align='center', line_mult=1.5, before_pt=48.0, after_pt=8.0)}"
            f"{_run_xml('投标人名称：' + (bidder or '【待补：投标人全称】'), fonts['body'], 14.0)}</w:p>"
        )
        paras.append(
            f"<w:p>{_ppr_xml(align='center', line_mult=1.5, after_pt=12.0)}"
            f"{_run_xml('日期：' + (bid_date or '【待补：投标日期】'), fonts['body'], 14.0)}</w:p>"
        )
        paras.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')

    for kind, val in blocks:
        if kind == "table":
            assert isinstance(val, TableData)
            paras.append(
                _build_table_xml(
                    val,
                    text_width_twips,
                    fonts["table"],
                    10.5,
                    header_shade="E8E8E8",
                    header_bold=True,
                    repeat_header=True,
                    line_mult=1.25,
                )
            )
            continue

        raw_line = str(val)
        if not raw_line.strip():
            continue
        m_atx = MD_ATX_RE.match(raw_line)
        if m_atx:
            level = len(m_atx.group(1))
            text = _clean_md_inline(m_atx.group(2))
            if level == 1 and not title_text and not BID_H1_RE.match(text):
                title_text = text
                paras.append(
                    f"<w:p>{_ppr_xml(style_id='Title', align='center', line_mult=1.3, before_pt=6.0, after_pt=12.0)}"
                    f"{_run_xml(text, fonts['title'], 20.0, bold=True)}</w:p>"
                )
            elif level == 1 or BID_H1_RE.match(text):
                paras.append(
                    f"<w:p>{_ppr_xml(style_id='Heading1', align='left', line_mult=1.4, before_pt=12.0, after_pt=6.0, keep_next=True, outline_lvl=0)}"
                    f"{_run_xml(text, fonts['h1'], 16.0, bold=True)}</w:p>"
                )
            elif level == 2 or BID_H2_RE.match(text):
                paras.append(
                    f"<w:p>{_ppr_xml(style_id='Heading2', align='left', line_mult=1.4, before_pt=8.0, after_pt=4.0, keep_next=True, outline_lvl=1)}"
                    f"{_run_xml(text, fonts['h2'], 14.0, bold=True)}</w:p>"
                )
            else:
                paras.append(
                    f"<w:p>{_ppr_xml(style_id='Heading3', align='left', line_mult=1.4, before_pt=4.0, after_pt=2.0, keep_next=True, outline_lvl=2)}"
                    f"{_run_xml(text, fonts['h3'], 12.0, bold=True)}</w:p>"
                )
            continue

        t = _clean_md_inline(raw_line)
        if BID_H3_RE.match(t):
            paras.append(
                f"<w:p>{_ppr_xml(style_id='Heading3', align='left', line_mult=1.4, before_pt=4.0, after_pt=2.0, keep_next=True, outline_lvl=2)}"
                f"{_run_xml(t, fonts['h3'], 12.0, bold=True)}</w:p>"
            )
        elif BID_H2_RE.match(t):
            paras.append(
                f"<w:p>{_ppr_xml(style_id='Heading2', align='left', line_mult=1.4, before_pt=8.0, after_pt=4.0, keep_next=True, outline_lvl=1)}"
                f"{_run_xml(t, fonts['h2'], 14.0, bold=True)}</w:p>"
            )
        elif BID_H1_RE.match(t):
            paras.append(
                f"<w:p>{_ppr_xml(style_id='Heading1', align='left', line_mult=1.4, before_pt=12.0, after_pt=6.0, keep_next=True, outline_lvl=0)}"
                f"{_run_xml(t, fonts['h1'], 16.0, bold=True)}</w:p>"
            )
        else:
            paras.append(
                f"<w:p>{_ppr_xml(style_id='Normal', align='both', line_mult=1.5, after_pt=3.0, first_line_chars=2.0, char_pt=12.0)}"
                f"{_run_xml(t, fonts['body'], 12.0)}</w:p>"
            )

    return paras, {"layout": "标书", "title": title_text, "issuer": "", "warnings": []}


def build_docx_bytes(
    lines: Sequence[str],
    *,
    layout: Optional[str] = None,
    meta: Optional[Dict[str, object]] = None,
    font_preset: Optional[str] = None,
    cover: bool = False,
) -> Tuple[bytes, Dict[str, object]]:
    """Build a zero-trace OOXML .docx byte payload and return (bytes, report)."""
    meta_dict = dict(meta or {})
    cleaned_lines = read_body_text("\n".join(lines))
    if not any(ln.strip() for ln in cleaned_lines):
        raise ValueError("输入正文为空，无法生成文档")

    chosen_layout = _detect_layout(cleaned_lines, meta_dict, layout)
    is_bid = chosen_layout == "标书"
    preset_name = font_preset or ("bid-song" if is_bid else "standard")
    if preset_name not in FONT_PRESETS:
        raise ValueError(f"未知字体预设：{preset_name}（可选：{'、'.join(FONT_PRESETS)}）")
    fonts = FONT_PRESETS[preset_name]

    blocks = _extract_blocks(cleaned_lines)
    if is_bid:
        paras, info = _bid_paragraphs(blocks, meta_dict, fonts, cover=cover)
    else:
        paras, info = _gongwen_paragraphs(blocks, chosen_layout, meta_dict, fonts)

    parts: List[Tuple[str, str]] = []
    overrides: List[str] = [
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>',
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>',
        '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>',
    ]
    rels: List[str] = [
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>',
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>',
    ]
    sect_refs: List[str] = []

    if is_bid:
        bid_header = str(meta_dict.get("页眉") or "").strip()
        parts.append(("word/footer1.xml", _footer_page_xml(fonts["page_num"], 10.5, align="center", dash=False)))
        overrides.append('<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>')
        rels.append('<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>')
        sect_refs.append('<w:footerReference w:type="default" r:id="rId3"/>')
        if bid_header:
            parts.append(("word/header1.xml", _bid_header_xml(bid_header, fonts["page_num"])))
            overrides.append('<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>')
            rels.append('<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>')
            sect_refs.append('<w:headerReference w:type="default" r:id="rId4"/>')
        if cover:
            parts.append(("word/footer2.xml", _blank_footer_xml()))
            overrides.append('<Override PartName="/word/footer2.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>')
            rels.append('<Relationship Id="rId5" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer2.xml"/>')
            sect_refs.append('<w:footerReference w:type="first" r:id="rId5"/>')
        even_odd = False
        top_mm, bottom_mm, left_mm, right_mm = 25.4, 25.4, 28.0, 26.0
        header_mm, footer_mm = 15.0, 17.5
        grid_xml = '<w:docGrid w:linePitch="312"/>'
        title_pg = "<w:titlePg/>" if cover else ""
    else:
        parts.append(("word/footer1.xml", _footer_page_xml(fonts["page_num"], 14.0, align="right", dash=True, side_chars=1.0, after_pt=7.0)))
        parts.append(("word/footer2.xml", _footer_page_xml(fonts["page_num"], 14.0, align="left", dash=True, side_chars=1.0, after_pt=7.0)))
        overrides.append('<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>')
        overrides.append('<Override PartName="/word/footer2.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>')
        rels.append('<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>')
        rels.append('<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer2.xml"/>')
        sect_refs.append('<w:footerReference w:type="default" r:id="rId3"/>')
        sect_refs.append('<w:footerReference w:type="even" r:id="rId4"/>')
        even_odd = True
        top_mm, bottom_mm, left_mm, right_mm = 37.0, 35.0, 28.0, 26.0
        header_mm, footer_mm = (28.0 if chosen_layout == "信函" else 15.0), 21.0
        grid_xml = '<w:docGrid w:type="linesAndChars" w:linePitch="578" w:charSpace="146"/>'
        title_pg = ""
        if chosen_layout == "信函":
            parts.append(("word/header1.xml", _letter_header_xml(str(info["issuer"]), fonts["title"])))
            parts.append(("word/footer3.xml", _letter_footer_xml()))
            overrides.append('<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>')
            overrides.append('<Override PartName="/word/footer3.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>')
            rels.append('<Relationship Id="rId5" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>')
            rels.append('<Relationship Id="rId6" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer3.xml"/>')
            sect_refs.append('<w:headerReference w:type="first" r:id="rId5"/>')
            sect_refs.append('<w:footerReference w:type="first" r:id="rId6"/>')
            title_pg = "<w:titlePg/>"

    sect_pr = (
        "<w:sectPr>"
        + "".join(sect_refs)
        + f'<w:pgSz w:w="{_mm_to_twips(210.0)}" w:h="{_mm_to_twips(297.0)}" w:code="9"/>'
        + f'<w:pgMar w:top="{_mm_to_twips(top_mm)}" w:right="{_mm_to_twips(right_mm)}" '
        + f'w:bottom="{_mm_to_twips(bottom_mm)}" w:left="{_mm_to_twips(left_mm)}" '
        + f'w:header="{_mm_to_twips(header_mm)}" w:footer="{_mm_to_twips(footer_mm)}" w:gutter="0"/>'
        + title_pg
        + grid_xml
        + "</w:sectPr>"
    )

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<w:document xmlns:w="{W_NS}" xmlns:r="{R_NS}"><w:body>'
        + "".join(paras)
        + sect_pr
        + "</w:body></w:document>\n"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        + "".join(overrides)
        + "</Types>\n"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>\n"
    )
    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(rels)
        + "</Relationships>\n"
    )

    all_parts = [
        ("[Content_Types].xml", content_types),
        ("_rels/.rels", root_rels),
        ("word/_rels/document.xml.rels", doc_rels),
        ("word/styles.xml", _styles_xml(fonts, is_bid=is_bid)),
        ("word/settings.xml", _settings_xml(even_odd)),
        ("word/document.xml", doc_xml),
    ] + parts

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for arc_name, xml_str in all_parts:
            zi = zipfile.ZipInfo(arc_name, date_time=ZIP_DATE)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 3
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, xml_str.encode("utf-8"), compresslevel=9)

    report = {
        "layout": chosen_layout,
        "font_preset": preset_name,
        "title": info["title"],
        "paragraphs": len(paras),
        "warnings": info["warnings"],
        "zero_trace": True,
    }
    return buf.getvalue(), report


def main(argv: Optional[Sequence[str]] = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(description="纯标准库无痕 Word 排版器（支持公文5版式与标书版式）")
    parser.add_argument("input", type=Path, help="输入正文文件（.txt / .md）")
    parser.add_argument("-o", "--output", type=Path, help="输出 .docx 路径")
    parser.add_argument("--layout", help="版式：红头、白头、材料、纪要、信函、标书")
    parser.add_argument("--meta", type=Path, help="可选版式信息 JSON 文件")
    parser.add_argument("--font-preset", choices=tuple(FONT_PRESETS), help="字体预设")
    parser.add_argument("--cover", action="store_true", help="标书模式添加封面页")
    parser.add_argument("--json", action="store_true", help="输出 JSON 报告")
    args = parser.parse_args(argv)

    if not args.input.is_file():
        print(f"错误：找不到输入文件 {args.input}", file=sys.stderr)
        return 2
    meta: Dict[str, object] = {}
    if args.meta:
        if not args.meta.is_file():
            print(f"错误：找不到版式信息文件 {args.meta}", file=sys.stderr)
            return 2
        try:
            meta = json.loads(args.meta.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            print(f"错误：版式信息 JSON 解析失败：{exc}", file=sys.stderr)
            return 2
    try:
        text = args.input.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        text = args.input.read_text(encoding="gb18030")

    try:
        raw, report = build_docx_bytes(
            text.splitlines(),
            layout=args.layout,
            meta=meta,
            font_preset=args.font_preset,
            cover=args.cover,
        )
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    out_path = args.output or args.input.with_suffix(".docx")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(raw)
    report["output"] = str(out_path)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"已生成无痕文档：{out_path}（版式：{report['layout']}，字体：{report['font_preset']}，段落/块数：{report['paragraphs']}）")
        for w in report["warnings"]:
            print(f"提示：{w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
