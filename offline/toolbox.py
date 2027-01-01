#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Local zero-network web toolbox for doccraft-skills (pure Python stdlib).

Security guarantees:
  - Strictly binds to loopback address 127.0.0.1 only (never accessible from LAN/WAN).
  - Zero outbound network requests, zero third-party packages, zero disk persistence of user text.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import re
import sys
import threading
import webbrowser
import zipfile
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "shared" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import audit_clean_docx  # noqa: E402
import build_docx  # noqa: E402
import doc_lint  # noqa: E402
import fact_diff  # noqa: E402
import secret_guard  # noqa: E402

LOOPBACK_HOST = "127.0.0.1"
DEFAULT_PORT = 8765


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def _extract_bytes_text(filename: str, raw: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".docx":
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            if "word/document.xml" not in zf.namelist():
                raise ValueError("缺少 word/document.xml，不是有效的 .docx 文件")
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
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("gb18030")


def _load_prompts(root: Path) -> List[Dict[str, object]]:
    items: List[Dict[str, object]] = []
    bundles_dir = root / "dist" / "bundles"
    if bundles_dir.is_dir():
        for p in sorted(bundles_dir.glob("*.md")):
            content = p.read_text(encoding="utf-8-sig")
            items.append({
                "id": f"bundle:{p.stem}",
                "title": f"【推荐合集】{p.stem}",
                "group": "合集",
                "chars": len(content),
                "content": content,
            })
    prompts_dir = root / "dist" / "prompts"
    if prompts_dir.is_dir():
        for p in sorted(prompts_dir.glob("*.md")):
            content = p.read_text(encoding="utf-8-sig")
            items.append({
                "id": f"prompt:{p.stem}",
                "title": p.stem,
                "group": "单技能",
                "chars": len(content),
                "content": content,
            })
    return items


def handle_api(path: str, payload: Optional[dict] = None, *, root: Path = ROOT) -> Tuple[int, Dict[str, object]]:
    """Pure in-memory API router for both HTTP server and unit tests."""
    data = payload or {}

    if path == "/api/prompts":
        items = _load_prompts(root)
        return 200, {"ok": True, "items": items}

    if path == "/api/extract":
        filename = str(data.get("filename") or "上传文件.txt")
        b64 = str(data.get("data_b64") or "")
        try:
            raw = base64.b64decode(b64, validate=True)
            text = _extract_bytes_text(filename, raw)
        except Exception as exc:
            return 400, {"ok": False, "error": f"读取文件失败：{exc}"}
        scan = secret_guard.scan_text(text)
        return 200, {"ok": True, "filename": Path(filename).name, "text": text, "scan": scan}

    if path == "/api/secret/scan":
        text = str(data.get("text") or "")
        extra_raw = str(data.get("extra") or "")
        extra = [x.strip() for x in re.split(r"[,，\n]", extra_raw) if x.strip()]
        scan = secret_guard.scan_text(text, extra_terms=extra)
        return 200, {"ok": True, **scan}

    if path == "/api/secret/mask":
        text = str(data.get("text") or "")
        names = [x.strip() for x in re.split(r"[,，\n]", str(data.get("names") or "")) if x.strip()]
        orgs = [x.strip() for x in re.split(r"[,，\n]", str(data.get("orgs") or "")) if x.strip()]
        masked, mapping = secret_guard.mask_text(text, names=names, orgs=orgs)
        return 200, {"ok": True, "masked": masked, "mapping": mapping, "count": len(mapping)}

    if path == "/api/secret/unmask":
        text = str(data.get("text") or "")
        mapping = data.get("mapping")
        if not isinstance(mapping, dict):
            return 400, {"ok": False, "error": "映射表格式必须为 JSON 对象"}
        restored = secret_guard.unmask_text(text, {str(k): str(v) for k, v in mapping.items()})
        return 200, {"ok": True, "restored": restored}

    if path == "/api/lint":
        text = str(data.get("text") or "")
        mode = str(data.get("mode") or "gongwen")
        if mode not in ("gongwen", "bid"):
            return 400, {"ok": False, "error": f"不支持的机检模式：{mode}"}
        req_text = str(data.get("req_text") or "") or None
        banned_raw = str(data.get("banned_text") or "")
        banned = [ln.strip() for ln in banned_raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
        rep = doc_lint.lint_text(text, mode=mode, req_text=req_text, banned_words=banned)
        return 200, {"ok": True, **rep}

    if path == "/api/fact_diff":
        orig = str(data.get("original") or "")
        rev = str(data.get("revised") or "")
        rep = fact_diff.compare_facts(orig, rev)
        return 200, {"ok": True, **rep}

    if path == "/api/format_docx":
        text = str(data.get("text") or "")
        layout = str(data.get("layout") or "").strip() or None
        font_preset = str(data.get("font_preset") or "").strip() or None
        cover = bool(data.get("cover"))
        meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
        try:
            raw, rep = build_docx.build_docx_bytes(
                text.splitlines(),
                layout=layout,
                meta=meta,
                font_preset=font_preset,
                cover=cover,
            )
        except ValueError as exc:
            return 400, {"ok": False, "error": str(exc)}
        audit = audit_clean_docx.audit_docx(raw)
        title = str(rep.get("title") or "").strip() or "成稿"
        safe_title = re.sub(r'[\\/:*?"<>|\s]+', "_", title)[:30]
        fname = f"{safe_title}.docx"
        return 200, {
            "ok": True,
            "filename": fname,
            "docx_b64": base64.b64encode(raw).decode("ascii"),
            "report": rep,
            "audit": audit,
        }

    if path == "/api/audit_docx":
        filename = str(data.get("filename") or "待检文档.docx")
        b64 = str(data.get("data_b64") or "")
        try:
            raw = base64.b64decode(b64, validate=True)
        except Exception as exc:
            return 400, {"ok": False, "error": f"文件解码失败：{exc}"}
        audit = audit_clean_docx.audit_docx(raw)
        return 200, {"ok": True, "filename": Path(filename).name, "audit": audit}

    return 404, {"ok": False, "error": f"未知接口：{path}"}


HTML_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>公文与标书本机工具箱（零联网）</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif; background: #f4f6f9; color: #1f2937; }
  header { background: #1e3a5f; color: #fff; padding: 14px 24px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; }
  header h1 { margin: 0; font-size: 18px; font-weight: 600; }
  .badge { background: rgba(255,255,255,0.16); padding: 4px 10px; border-radius: 999px; font-size: 12px; }
  .tabs { display: flex; flex-wrap: wrap; gap: 6px; padding: 12px 24px 0; background: #fff; border-bottom: 1px solid #e5e7eb; }
  .tab { padding: 10px 16px; border: none; background: transparent; cursor: pointer; font-size: 14px; color: #4b5563; border-bottom: 2px solid transparent; }
  .tab.active { color: #1e3a5f; font-weight: 600; border-bottom-color: #1e3a5f; }
  main { max-width: 1120px; margin: 18px auto; padding: 0 16px 36px; }
  .panel { display: none; background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 20px; }
  .panel.active { display: block; }
  .row { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; margin-bottom: 12px; }
  .grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
  @media (max-width: 820px) { .grid2 { grid-template-columns: 1fr; } }
  label { font-size: 13px; color: #374151; font-weight: 600; display: block; margin-bottom: 4px; }
  textarea, input[type="text"], select { width: 100%; padding: 8px 10px; border: 1px solid #d1d5db; border-radius: 6px; font-size: 13.5px; font-family: inherit; }
  textarea { min-height: 220px; resize: vertical; line-height: 1.55; }
  button.btn { padding: 8px 16px; border: 1px solid #d1d5db; border-radius: 6px; background: #fff; color: #1f2937; cursor: pointer; font-size: 13.5px; }
  button.btn:hover { background: #f3f4f6; }
  button.primary { background: #1e3a5f; color: #fff; border-color: #1e3a5f; font-weight: 600; }
  button.primary:hover { background: #162c48; }
  button.danger { background: #b91c1c; color: #fff; border-color: #b91c1c; }
  .result { margin-top: 12px; padding: 12px; border-radius: 6px; background: #f9fafb; border: 1px solid #e5e7eb; font-size: 13.5px; white-space: pre-wrap; line-height: 1.6; }
  .ok { border-color: #10b981; background: #ecfdf5; color: #065f46; }
  .warn { border-color: #f59e0b; background: #fffbeb; color: #92400e; }
  .err { border-color: #ef4444; background: #fef2f2; color: #991b1b; }
  .hint { font-size: 12.5px; color: #6b7280; margin: 4px 0 10px; }
  .inline { width: auto !important; min-width: 150px; }
</style>
</head>
<body>
<header>
  <h1>公文与标书本机工具箱</h1>
  <span class="badge">仅本机回环 127.0.0.1 · 零联网 · 正文不落盘</span>
</header>

<div class="tabs">
  <button class="tab active" onclick="showTab(0)">① 提示词一键复制</button>
  <button class="tab" onclick="showTab(1)">② 保密扫描与脱敏</button>
  <button class="tab" onclick="showTab(2)">③ 公文与标书机检</button>
  <button class="tab" onclick="showTab(3)">④ 改稿事实核对</button>
  <button class="tab" onclick="showTab(4)">⑤ 无痕 Word 排版与体检</button>
</div>

<main>
  <!-- Tab 0: Prompts -->
  <section class="panel active" id="p0">
    <div class="row">
      <select id="promptSel" class="inline" style="min-width:300px" onchange="renderPrompt()"></select>
      <button class="btn primary" onclick="copyPrompt()">一键复制全文</button>
      <span id="promptStat" class="hint" style="margin:0"></span>
    </div>
    <p class="hint">适用于内网大模型或 DeepSeek / 豆包 / Kimi 等网页版：选好合集或单技能，点“一键复制全文”贴入新对话开头即可。</p>
    <textarea id="promptBox" readonly style="min-height:360px"></textarea>
  </section>

  <!-- Tab 1: Secret Guard -->
  <section class="panel" id="p1">
    <div class="row">
      <input type="file" id="secFile" accept=".txt,.md,.docx" onchange="loadFileTo('secFile','secIn','secRes')">
      <button class="btn primary" onclick="runSecScan()">扫描涉密与隐私</button>
      <button class="btn" onclick="runMask()">一键脱敏</button>
      <button class="btn" onclick="runUnmask()">还原回原文</button>
    </div>
    <div class="grid2">
      <div>
        <label>原文 / 脱敏后文本</label>
        <textarea id="secIn" placeholder="粘贴需要检查或脱敏的文字，或上方选择 .docx/.txt 文件导入..."></textarea>
      </div>
      <div>
        <label>附加人名 / 单位（逗号分隔，脱敏用）与映射表</label>
        <input type="text" id="secNames" placeholder="人名，例如：张三,李四" style="margin-bottom:8px">
        <input type="text" id="secOrgs" placeholder="单位名，例如：某某公司" style="margin-bottom:8px">
        <textarea id="secMap" style="min-height:142px" placeholder="脱敏后自动生成 JSON 映射表（请保存在本机，还原时使用）"></textarea>
      </div>
    </div>
    <div id="secRes" class="result">等待检测...</div>
  </section>

  <!-- Tab 2: Lint -->
  <section class="panel" id="p2">
    <div class="row">
      <select id="lintMode" class="inline" onchange="toggleReq()">
        <option value="gongwen">公文模式</option>
        <option value="bid">标书模式（含 ★/▲ 核对与口径检查）</option>
      </select>
      <input type="file" id="lintFile" accept=".txt,.md,.docx" onchange="loadFileTo('lintFile','lintIn','lintRes')">
      <button class="btn primary" onclick="runLint()">开始机检</button>
    </div>
    <div class="grid2">
      <div>
        <label>待检正文</label>
        <textarea id="lintIn" placeholder="粘贴公文或标书正文，或上方导入 .docx/.txt..."></textarea>
      </div>
      <div>
        <div id="reqWrap" style="display:none;margin-bottom:10px">
          <label>招标需求清单（用于核对 ★ / ▲ 实质性条款）</label>
          <textarea id="lintReq" style="min-height:110px" placeholder="粘贴含 ★ 或 ▲ 的招标要求行..."></textarea>
        </div>
        <label>自定义禁用词（每行一个，可选）</label>
        <textarea id="lintBan" style="min-height:100px" placeholder="例如：&#10;赋能&#10;抓手"></textarea>
      </div>
    </div>
    <div id="lintRes" class="result">等待机检...</div>
  </section>

  <!-- Tab 3: Fact Diff -->
  <section class="panel" id="p3">
    <div class="row">
      <button class="btn primary" onclick="runFactDiff()">比对原稿与改稿事实</button>
    </div>
    <div class="grid2">
      <div>
        <label>原稿</label>
        <input type="file" id="diffAFile" accept=".txt,.md,.docx" style="margin-bottom:6px" onchange="loadFileTo('diffAFile','diffA','diffRes')">
        <textarea id="diffA" placeholder="粘贴或导入原稿..."></textarea>
      </div>
      <div>
        <label>改后稿</label>
        <input type="file" id="diffBFile" accept=".txt,.md,.docx" style="margin-bottom:6px" onchange="loadFileTo('diffBFile','diffB','diffRes')">
        <textarea id="diffB" placeholder="粘贴或导入改后稿..."></textarea>
      </div>
    </div>
    <div id="diffRes" class="result">等待比对...</div>
  </section>

  <!-- Tab 4: Format & Audit -->
  <section class="panel" id="p4">
    <div class="row">
      <select id="fmtLayout" class="inline" onchange="toggleBidFields()">
        <option value="红头">公文 · 红头</option>
        <option value="白头">公文 · 白头</option>
        <option value="材料">公文 · 材料</option>
        <option value="纪要">公文 · 纪要</option>
        <option value="信函">公文 · 信函</option>
        <option value="标书">标书（多级大纲+表格）</option>
      </select>
      <select id="fmtPreset" class="inline">
        <option value="">默认字体预设</option>
        <option value="standard">公文标准（仿宋_GB2312）</option>
        <option value="fangzheng-gbk">方正 GBK 字体族</option>
        <option value="bid-song">标书宋体（黑体+宋体）</option>
        <option value="bid-yahei">标书微软雅黑</option>
      </select>
      <label style="display:inline-flex;align-items:center;gap:4px;margin:0;font-weight:normal">
        <input type="checkbox" id="fmtCover"> 标书加封面页
      </label>
      <button class="btn primary" onclick="runFormat()">生成并下载无痕 Word</button>
    </div>
    <div class="grid2" style="margin-bottom:10px">
      <input type="text" id="metaIssuer" placeholder="发文机关标志 / 项目名称（可选）">
      <input type="text" id="metaDocno" placeholder="发文字号 / 项目编号（可选）">
    </div>
    <div class="grid2" style="margin-bottom:10px">
      <input type="text" id="metaSigner" placeholder="签发人 / 投标人名称（可选）">
      <input type="text" id="metaTail" placeholder="抄送单位 / 标书页眉（可选）">
    </div>
    <textarea id="fmtIn" placeholder="粘贴公文或标书正文（含 Markdown 表格与【起草说明】均可，【起草说明】之后自动忽略）..."></textarea>
    <div id="fmtRes" class="result">生成后将自动在本机执行无痕拆包体检。</div>

    <hr style="margin:20px 0;border:none;border-top:1px solid #e5e7eb">
    <div class="row">
      <strong>单独体检任意 .docx 是否含隐藏标记：</strong>
      <input type="file" id="auditFile" accept=".docx" onchange="runAuditUpload()">
    </div>
    <div id="auditRes" class="result">选择任意 .docx 文件，立即检查是否含 docProps 作者/软件属性、tblCaption、rsid 或零宽字符。</div>
  </section>
</main>

<script>
var PROMPTS = [];
function showTab(i){
  document.querySelectorAll('.tab').forEach((t, idx) => t.classList.toggle('active', idx === i));
  document.querySelectorAll('.panel').forEach((p, idx) => p.classList.toggle('active', idx === i));
}
async function postJson(url, body){
  const r = await fetch(url, { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body) });
  return await r.json();
}
function setBox(id, text, cls){
  const el = document.getElementById(id);
  el.className = 'result ' + (cls || '');
  el.textContent = text;
}
function b64FromFile(file){
  return new Promise((res, rej) => {
    const rd = new FileReader();
    rd.onload = () => {
      const bytes = new Uint8Array(rd.result);
      let bin = '';
      for(let i = 0; i < bytes.length; i += 0x8000){
        bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
      }
      res(btoa(bin));
    };
    rd.onerror = rej;
    rd.readAsArrayBuffer(file);
  });
}
async function loadFileTo(inputId, targetId, resId){
  const f = document.getElementById(inputId).files[0];
  if(!f) return;
  const b64 = await b64FromFile(f);
  const d = await postJson('/api/extract', { filename: f.name, data_b64: b64 });
  if(!d.ok){ setBox(resId, d.error, 'err'); return; }
  document.getElementById(targetId).value = d.text;
  if(d.scan && d.scan.has_secrecy){
    setBox(resId, '【警告】导入文件 ' + d.filename + ' 检测到涉密标识！请立即停止在联网模型中使用。', 'err');
  } else {
    setBox(resId, '已导入 ' + d.filename + '（检测到敏感项 ' + (d.scan ? d.scan.total : 0) + ' 处）', 'ok');
  }
}
async function initPrompts(){
  const r = await fetch('/api/prompts');
  const d = await r.json();
  PROMPTS = d.items || [];
  const sel = document.getElementById('promptSel');
  sel.innerHTML = '';
  PROMPTS.forEach((it, idx) => {
    const opt = document.createElement('option');
    opt.value = idx;
    opt.textContent = it.title + '（' + it.chars + '字）';
    sel.appendChild(opt);
  });
  renderPrompt();
}
function renderPrompt(){
  const idx = document.getElementById('promptSel').value || 0;
  const it = PROMPTS[idx];
  if(!it) return;
  document.getElementById('promptBox').value = it.content;
  document.getElementById('promptStat').textContent = it.group + ' · ' + it.chars + ' 字符';
}
async function copyPrompt(){
  const box = document.getElementById('promptBox');
  if(navigator.clipboard && navigator.clipboard.writeText){
    await navigator.clipboard.writeText(box.value);
  } else {
    box.select(); document.execCommand('copy');
  }
  document.getElementById('promptStat').textContent = '已复制到剪贴板！';
}
async function runSecScan(){
  const d = await postJson('/api/secret/scan', { text: document.getElementById('secIn').value });
  if(!d.ok){ setBox('secRes', d.error, 'err'); return; }
  if(d.total === 0){ setBox('secRes', '未发现涉密标识或敏感个人信息。', 'ok'); return; }
  const lines = d.hits.map(h => '第' + h.line + '行 [' + h.label + ']：' + h.value);
  setBox('secRes', (d.has_secrecy ? '【高危：含涉密标识】\n' : '发现敏感信息：\n') + lines.join('\n'), d.has_secrecy ? 'err' : 'warn');
}
async function runMask(){
  const d = await postJson('/api/secret/mask', {
    text: document.getElementById('secIn').value,
    names: document.getElementById('secNames').value,
    orgs: document.getElementById('secOrgs').value,
  });
  if(!d.ok){ setBox('secRes', d.error, 'err'); return; }
  document.getElementById('secIn').value = d.masked;
  document.getElementById('secMap').value = JSON.stringify(d.mapping, null, 2);
  setBox('secRes', '已完成本机脱敏（共替换 ' + d.count + ' 项）。现在可安全复制左侧脱敏文本给大模型，右侧映射表请留在本地。', 'ok');
}
async function runUnmask(){
  let mapping = {};
  try { mapping = JSON.parse(document.getElementById('secMap').value || '{}'); }
  catch(e){ setBox('secRes', '右侧映射表 JSON 格式不正确：' + e.message, 'err'); return; }
  const d = await postJson('/api/secret/unmask', { text: document.getElementById('secIn').value, mapping });
  if(!d.ok){ setBox('secRes', d.error, 'err'); return; }
  document.getElementById('secIn').value = d.restored;
  setBox('secRes', '已根据本机映射表还原为原始名称与号码。', 'ok');
}
function toggleReq(){
  document.getElementById('reqWrap').style.display = document.getElementById('lintMode').value === 'bid' ? 'block' : 'none';
}
async function runLint(){
  const d = await postJson('/api/lint', {
    text: document.getElementById('lintIn').value,
    mode: document.getElementById('lintMode').value,
    req_text: document.getElementById('lintReq').value,
    banned_text: document.getElementById('lintBan').value,
  });
  if(!d.ok){ setBox('lintRes', d.error, 'err'); return; }
  const s = d.summary;
  const head = '机检结果（' + d.mode + '）：P0 必改 ' + s.P0 + ' 项，P1 建议 ' + s.P1 + ' 项，P2 提示 ' + s.P2 + ' 项';
  const lines = d.issues.map(it => '[' + it.level + '][' + it.id + '] ' + (it.line ? '第' + it.line + '行' : '全文') + '：' + it.message + (it.excerpt ? '（' + it.excerpt + '）' : ''));
  const cls = s.P0 > 0 ? 'err' : (s.P1 > 0 ? 'warn' : 'ok');
  setBox('lintRes', head + (lines.length ? '\n\n' + lines.join('\n') : '\n未检出问题。'), cls);
}
async function runFactDiff(){
  const d = await postJson('/api/fact_diff', {
    original: document.getElementById('diffA').value,
    revised: document.getElementById('diffB').value,
  });
  if(!d.ok){ setBox('diffRes', d.error, 'err'); return; }
  if(d.consistent){ setBox('diffRes', '事实核对通过：共核对 ' + d.original_count + ' 项关键事实，无增删改动。', 'ok'); return; }
  let msg = '事实核对发现差异：\n';
  if(d.missing.length) msg += '  原稿有但改后缺失：' + d.missing.join('、') + '\n';
  if(d.added.length) msg += '  改后新增（疑似编造）：' + d.added.join('、') + '\n';
  setBox('diffRes', msg, 'err');
}
function toggleBidFields(){}
async function runFormat(){
  const layout = document.getElementById('fmtLayout').value;
  const meta = {};
  const v1 = document.getElementById('metaIssuer').value.trim();
  const v2 = document.getElementById('metaDocno').value.trim();
  const v3 = document.getElementById('metaSigner').value.trim();
  const v4 = document.getElementById('metaTail').value.trim();
  if(layout === '标书'){
    if(v1) meta['项目名称'] = v1;
    if(v2) meta['项目编号'] = v2;
    if(v3) meta['投标人'] = v3;
    if(v4) meta['页眉'] = v4;
  } else {
    if(v1) meta['发文机关标志'] = v1;
    if(v2) meta['发文字号'] = v2;
    if(v3) meta['签发人'] = v3;
    if(v4) meta['抄送'] = v4;
  }
  const d = await postJson('/api/format_docx', {
    text: document.getElementById('fmtIn').value,
    layout,
    font_preset: document.getElementById('fmtPreset').value,
    cover: document.getElementById('fmtCover').checked,
    meta,
  });
  if(!d.ok){ setBox('fmtRes', d.error, 'err'); return; }
  const bin = atob(d.docx_b64);
  const arr = new Uint8Array(bin.length);
  for(let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
  const blob = new Blob([arr], { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = d.filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  const aOk = d.audit && d.audit.clean;
  setBox('fmtRes', '已下载：' + d.filename + '\n无痕审计：' + (aOk ? '通过（0 项违规，无 docProps/tblCaption/rsid/零宽字符）' : d.audit.violations.join('；')), aOk ? 'ok' : 'err');
}
async function runAuditUpload(){
  const f = document.getElementById('auditFile').files[0];
  if(!f) return;
  const b64 = await b64FromFile(f);
  const d = await postJson('/api/audit_docx', { filename: f.name, data_b64: b64 });
  if(!d.ok){ setBox('auditRes', d.error, 'err'); return; }
  const au = d.audit;
  if(au.clean){
    setBox('auditRes', '审计通过（0 项违规）：' + d.filename + '（共 ' + au.parts.length + ' 个标准部件，无元数据与隐藏标记）', 'ok');
  } else {
    setBox('auditRes', '审计未通过（' + au.violations.length + ' 项违规）：\n- ' + au.violations.join('\n- '), 'err');
  }
}
initPrompts();
</script>
</body>
</html>
"""


class ToolboxHandler(BaseHTTPRequestHandler):
    root_dir: Path = ROOT

    def log_message(self, format: str, *args) -> None:
        return  # Keep local console quiet

    def _send_json(self, code: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/" or self.path.startswith("/?"):
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/api/prompts":
            code, rep = handle_api("/api/prompts", {}, root=self.root_dir)
            self._send_json(code, rep)
            return
        self._send_json(404, {"ok": False, "error": "Not found"})

    def do_POST(self) -> None:
        try:
            length = int(self.headers.get("Content-Length") or "0")
            if length > 25 * 1024 * 1024:
                self._send_json(413, {"ok": False, "error": "请求体积过大"})
                return
            raw = self.rfile.read(length) if length > 0 else b"{}"
            payload = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            self._send_json(400, {"ok": False, "error": f"JSON 解析失败：{exc}"})
            return
        code, rep = handle_api(self.path, payload, root=self.root_dir)
        self._send_json(code, rep)


def create_server(host: str = LOOPBACK_HOST, port: int = DEFAULT_PORT, *, root: Path = ROOT) -> ThreadingHTTPServer:
    """Create local HTTP server strictly bound to 127.0.0.1."""
    if host != LOOPBACK_HOST:
        raise ValueError(f"安全限制：本机工具箱仅允许绑定 {LOOPBACK_HOST}，拒绝绑定 {host}")

    class _BoundHandler(ToolboxHandler):
        root_dir = root

    try:
        return ThreadingHTTPServer((LOOPBACK_HOST, port), _BoundHandler)
    except OSError:
        if port == 0:
            raise
        return ThreadingHTTPServer((LOOPBACK_HOST, 0), _BoundHandler)


def main(argv: Optional[Sequence[str]] = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(description="启动 doccraft-skills 本机零联网网页工具箱")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="监听端口（默认 8765，被占用时自动分配）")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    args = parser.parse_args(argv)

    server = create_server(LOOPBACK_HOST, args.port, root=ROOT)
    bound_port = server.server_address[1]
    url = f"http://{LOOPBACK_HOST}:{bound_port}/"
    print(f"本机零联网工具箱已启动：{url}")
    print("（仅监听 127.0.0.1，不联网、不保存正文；按 Ctrl+C 停止）")
    if not args.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n工具箱已关闭。")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
