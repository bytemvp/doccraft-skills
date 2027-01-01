#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AST static security auditor (zero network, zero subprocess, zero dynamic execution).

Scans all .py files in the repository (excluding .git, __pycache__, dist).
Allows http.server (not http.client) and webbrowser ONLY in offline/toolbox.py,
and verifies offline/toolbox.py strictly binds to 127.0.0.1.
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_MODULES = frozenset({
    "urllib",
    "urllib3",
    "requests",
    "httpx",
    "aiohttp",
    "socket",
    "http",
    "ftplib",
    "smtplib",
    "ssl",
    "xmlrpc",
    "websocket",
    "paramiko",
    "openai",
    "anthropic",
    "subprocess",
    "ctypes",
})

FORBIDDEN_CALLS = frozenset({"eval", "exec", "compile", "__import__"})
FORBIDDEN_ATTR_CALLS = frozenset({("os", "system"), ("os", "popen"), ("os", "spawnl"), ("os", "spawnv")})
SKIP_DIRS = frozenset({".git", "__pycache__", "dist", ".pytest_cache"})
LOOPBACK_TOOLBOX_REL = "offline/toolbox.py"


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def audit_file(path: Path, *, rel_path: Optional[str] = None) -> List[Dict[str, object]]:
    """Audit a single Python source file via AST."""
    violations: List[Dict[str, object]] = []
    source = path.read_text(encoding="utf-8-sig")
    rel = rel_path or path.as_posix()
    is_toolbox = rel == LOOPBACK_TOOLBOX_REL

    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        return [{"file": str(path), "line": exc.lineno or 0, "reason": f"语法错误：{exc.msg}"}]

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.name
                top = name.split(".")[0]
                if is_toolbox and name in ("http.server", "webbrowser"):
                    continue
                if top in FORBIDDEN_MODULES:
                    violations.append({"file": str(path), "line": node.lineno, "reason": f"禁止导入模块：{name}"})
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            top = mod.split(".")[0]
            if is_toolbox and mod == "http.server":
                continue
            if top in FORBIDDEN_MODULES:
                violations.append({"file": str(path), "line": node.lineno, "reason": f"禁止从模块导入：{mod}"})
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                violations.append({"file": str(path), "line": node.lineno, "reason": f"禁止动态调用：{node.func.id}()"})
            elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                pair = (node.func.value.id, node.func.attr)
                if pair in FORBIDDEN_ATTR_CALLS:
                    violations.append({"file": str(path), "line": node.lineno, "reason": f"禁止系统命令调用：{pair[0]}.{pair[1]}()"})

    if is_toolbox:
        if '"127.0.0.1"' not in source and "'127.0.0.1'" not in source:
            violations.append({"file": str(path), "line": 1, "reason": "toolbox.py 必须显式限定仅绑定 127.0.0.1 回环地址"})
        if '"0.0.0.0"' in source or "'0.0.0.0'" in source or '("",' in source or "(''," in source:
            violations.append({"file": str(path), "line": 1, "reason": "toolbox.py 禁止绑定 0.0.0.0 或通配监听地址"})

    return violations


def audit_repo(root: Path = ROOT) -> Dict[str, object]:
    """Audit all Python files under root."""
    py_files: List[Path] = []
    for p in sorted(root.rglob("*.py")):
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        py_files.append(p)

    all_violations: List[Dict[str, object]] = []
    whitelist_notes: List[str] = []
    for p in py_files:
        rel = p.relative_to(root).as_posix()
        all_violations.extend(audit_file(p, rel_path=rel))
        if rel == LOOPBACK_TOOLBOX_REL:
            whitelist_notes.append(
                "offline/toolbox.py：仅使用 Python 标准库 http.server（禁用 http.client）与 webbrowser，"
                "且代码强制绑定 127.0.0.1 本机回环地址，局域网与公网均不可访问。"
            )

    return {
        "clean": len(all_violations) == 0,
        "files_checked": len(py_files),
        "violations": all_violations,
        "whitelist_notes": whitelist_notes,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(description="全仓库 Python AST 零外联、零子进程静态安全审计")
    parser.add_argument("--root", type=Path, default=ROOT, help="仓库根目录")
    parser.add_argument("--strict", action="store_true", help="发现违规时退出码为 1")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式报告")
    args = parser.parse_args(argv)

    res = audit_repo(args.root)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"AST 安全审计完成：共检查 {res['files_checked']} 个 Python 文件，违规 {len(res['violations'])} 项。")
        for note in res["whitelist_notes"]:
            print(f"  [白名单] {note}")
        for v in res["violations"]:
            print(f"  - {v['file']}:{v['line']} {v['reason']}")

    if (args.strict or not res["clean"]) and not res["clean"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
