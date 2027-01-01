#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-contained skill installer for local coding agents (pure Python stdlib).

Supports:
  - Auto-detecting installed local agent tools (--auto, default when no --target given)
  - Safe incremental upgrade with timestamped backup into doccraft-backups/
  - Read-only environment & installation check (--doctor)
  - Preview (--dry-run) and clean uninstall (--uninstall --yes)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent

TARGETS: Dict[str, Path] = {
    "antigravity": Path.home() / ".gemini" / "config" / "skills",
    "claude": Path.home() / ".claude" / "skills",
    "codex": Path.home() / ".codex" / "skills",
    "cursor": Path.home() / ".cursor" / "skills",
    "agents": Path.home() / ".agents" / "skills",
}

TARGET_MARKERS: Dict[str, Path] = {
    "antigravity": Path.home() / ".gemini",
    "claude": Path.home() / ".claude",
    "codex": Path.home() / ".codex",
    "cursor": Path.home() / ".cursor",
    "agents": Path.home() / ".agents",
}

SKILL_SCRIPTS: Dict[str, List[str]] = {
    "doc-router": ["secret_guard.py"],
    "doc-draft": ["doc_lint.py", "secret_guard.py"],
    "doc-bid": ["doc_lint.py", "secret_guard.py"],
    "doc-polish": ["fact_diff.py", "doc_lint.py"],
    "doc-review": ["doc_lint.py", "fact_diff.py", "secret_guard.py"],
    "doc-format": ["build_docx.py", "audit_clean_docx.py"],
}


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def available_skills(root: Path = ROOT) -> List[str]:
    skills_dir = root / "skills"
    return sorted(p.name for p in skills_dir.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())


def detect_targets() -> List[Tuple[str, Path]]:
    """Return list of (target_name, skills_dir) whose parent agent directory exists."""
    found: List[Tuple[str, Path]] = []
    for name, marker in TARGET_MARKERS.items():
        if marker.is_dir():
            found.append((name, TARGETS[name]))
    return found


def resolve_dest(target: str, custom_dir: Optional[Path]) -> Path:
    if target == "custom":
        if not custom_dir:
            raise ValueError("使用 --target custom 时必须指定 --dir <目录>")
        return custom_dir
    if target not in TARGETS:
        raise ValueError(f"不支持的目标：{target}（可选：{', '.join(TARGETS)}, custom）")
    return TARGETS[target]


def _source_digest(skill_name: str, root: Path) -> str:
    """Compute deterministic SHA-256 across all staged files for a skill."""
    h = hashlib.sha256()
    src_skill = root / "skills" / skill_name
    entries: List[Tuple[str, Path]] = []
    for p in sorted(src_skill.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            entries.append((p.relative_to(src_skill).as_posix(), p))
    for doc_name in ("guardrails.md", "output-spec.md"):
        entries.append((f"references/_shared/{doc_name}", root / "shared" / doc_name))
    for script_name in sorted(SKILL_SCRIPTS.get(skill_name, [])):
        entries.append((f"scripts/{script_name}", root / "shared" / "scripts" / script_name))
    entries.sort(key=lambda item: item[0])
    for rel, path in entries:
        h.update(rel.encode("utf-8"))
        h.update(b"\x00")
        h.update(path.read_bytes())
        h.update(b"\x00")
    return h.hexdigest()


def _dir_digest(skill_dir: Path) -> str:
    """Compute deterministic SHA-256 of an already-installed skill directory."""
    if not skill_dir.is_dir():
        return ""
    h = hashlib.sha256()
    files: List[Tuple[str, Path]] = []
    for p in sorted(skill_dir.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            files.append((p.relative_to(skill_dir).as_posix(), p))
    files.sort(key=lambda item: item[0])
    for rel, path in files:
        h.update(rel.encode("utf-8"))
        h.update(b"\x00")
        h.update(path.read_bytes())
        h.update(b"\x00")
    return h.hexdigest()


def _stage_skill_files(skill_name: str, dst_skill: Path, root: Path) -> None:
    src_skill = root / "skills" / skill_name
    shutil.copytree(src_skill, dst_skill)
    shared_dst = dst_skill / "references" / "_shared"
    shared_dst.mkdir(parents=True, exist_ok=True)
    for doc_name in ("guardrails.md", "output-spec.md"):
        shutil.copy2(root / "shared" / doc_name, shared_dst / doc_name)
    scripts_dst = dst_skill / "scripts"
    scripts_dst.mkdir(parents=True, exist_ok=True)
    for script_name in SKILL_SCRIPTS.get(skill_name, []):
        shutil.copy2(root / "shared" / "scripts" / script_name, scripts_dst / script_name)


def install_skills(
    dest_root: Path,
    *,
    skills: Optional[Sequence[str]] = None,
    dry_run: bool = False,
    root: Path = ROOT,
    timestamp: Optional[str] = None,
) -> Dict[str, object]:
    """Install or safely upgrade selected skills in self-contained form into dest_root."""
    all_names = available_skills(root)
    chosen = list(skills) if skills else all_names
    unknown = [s for s in chosen if s not in all_names]
    if unknown:
        raise ValueError(f"未知技能名称：{', '.join(unknown)}")

    stamp = timestamp or datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_root = dest_root.parent / "doccraft-backups" / stamp
    actions: List[Dict[str, str]] = []
    counts = {"installed": 0, "updated": 0, "up_to_date": 0}
    used_backup = False

    for name in chosen:
        dst_skill = dest_root / name
        src_hash = _source_digest(name, root)
        if not dst_skill.exists():
            status = "installed"
            counts["installed"] += 1
            if not dry_run:
                dest_root.mkdir(parents=True, exist_ok=True)
                _stage_skill_files(name, dst_skill, root)
        elif _dir_digest(dst_skill) == src_hash:
            status = "up_to_date"
            counts["up_to_date"] += 1
        else:
            status = "updated"
            counts["updated"] += 1
            used_backup = True
            if not dry_run:
                backup_root.mkdir(parents=True, exist_ok=True)
                bkp_target = backup_root / name
                if bkp_target.exists():
                    shutil.rmtree(bkp_target)
                shutil.move(str(dst_skill), str(bkp_target))
                _stage_skill_files(name, dst_skill, root)

        actions.append({
            "skill": name,
            "status": status,
            "source": str(root / "skills" / name),
            "destination": str(dst_skill),
        })

    return {
        "target_dir": str(dest_root),
        "dry_run": dry_run,
        "installed": actions,
        "counts": counts,
        "backup_dir": str(backup_root) if used_backup else "",
    }


def uninstall_skills(
    dest_root: Path,
    *,
    skills: Optional[Sequence[str]] = None,
    dry_run: bool = False,
    root: Path = ROOT,
) -> Dict[str, object]:
    all_names = available_skills(root)
    chosen = list(skills) if skills else all_names
    removed: List[str] = []
    for name in chosen:
        target = dest_root / name
        if target.exists():
            removed.append(str(target))
            if not dry_run:
                shutil.rmtree(target)
    return {"target_dir": str(dest_root), "dry_run": dry_run, "removed": removed}


def doctor_report(root: Path = ROOT) -> Dict[str, object]:
    """Read-only environment and installed-skills inspection."""
    py_ok = sys.version_info >= (3, 9)
    all_names = available_skills(root)
    src_hashes = {name: _source_digest(name, root) for name in all_names}
    detected = detect_targets()
    targets_info: List[Dict[str, object]] = []

    for tname, tdir in detected:
        skill_states: List[Dict[str, str]] = []
        for sname in all_names:
            sdir = tdir / sname
            if not sdir.exists():
                st = "not_installed"
            elif _dir_digest(sdir) == src_hashes[sname]:
                st = "up_to_date"
            else:
                st = "outdated"
            skill_states.append({"skill": sname, "status": st})
        targets_info.append({"target": tname, "path": str(tdir), "skills": skill_states})

    return {
        "python_version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "python_ok": py_ok,
        "detected_targets": targets_info,
    }


def _print_install_summary(res: Dict[str, object], label: str) -> None:
    dry_tag = "（演练模式，未写入）" if res["dry_run"] else ""
    c = res["counts"]
    print(
        f"[{label}] 目标 {res['target_dir']}{dry_tag}："
        f"新装 {c['installed']} 个，更新 {c['updated']} 个，已是最新 {c['up_to_date']} 个"
    )
    status_zh = {"installed": "新装", "updated": "已更新", "up_to_date": "已是最新"}
    for it in res["installed"]:
        print(f"  - {it['skill']}: {status_zh.get(it['status'], it['status'])} -> {it['destination']}")
    if res.get("backup_dir"):
        print(f"  旧版本已自动备份至：{res['backup_dir']}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(description="将 doccraft-skills 自包含安装到本地 Agent 工具目录")
    parser.add_argument("--target", choices=tuple(TARGETS) + ("custom",), help="安装目标")
    parser.add_argument("--dir", type=Path, help="配合 --target custom 指定目标根目录")
    parser.add_argument("--auto", action="store_true", help="自动探测本机全部已装 Agent 工具并安装")
    parser.add_argument("--skills", help="只安装指定技能（逗号分隔）")
    parser.add_argument("--list-targets", action="store_true", help="列出支持的安装目标与路径")
    parser.add_argument("--doctor", action="store_true", help="只读体检：检查 Python 版本与各工具安装状态")
    parser.add_argument("--dry-run", action="store_true", help="仅预览计划操作，不写入文件")
    parser.add_argument("--uninstall", action="store_true", help="卸载已安装的技能目录")
    parser.add_argument("--yes", action="store_true", help="跳过卸载确认")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式结果")
    args = parser.parse_args(argv)

    if args.list_targets:
        info = {k: str(v) for k, v in TARGETS.items()}
        if args.json:
            print(json.dumps(info, ensure_ascii=False, indent=2))
        else:
            for k, v in info.items():
                print(f"{k:12s} -> {v}")
        return 0

    if args.doctor:
        rep = doctor_report(ROOT)
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            py_flag = "通过" if rep["python_ok"] else "版本过低（需 3.9+）"
            print(f"Python 版本：{rep['python_version']}（{py_flag}）")
            if not rep["detected_targets"]:
                print("未检测到常见本地 Agent 工具目录（如 ~/.gemini、~/.claude、~/.codex、~/.cursor、~/.agents）。")
            for t in rep["detected_targets"]:
                installed_cnt = sum(1 for s in t["skills"] if s["status"] != "not_installed")
                outdated_cnt = sum(1 for s in t["skills"] if s["status"] == "outdated")
                print(f"目标 {t['target']} ({t['path']})：已装 {installed_cnt}/{len(t['skills'])}，待更新 {outdated_cnt}")
                for s in t["skills"]:
                    zh = {"up_to_date": "已是最新", "outdated": "有新版可更新", "not_installed": "未安装"}[s["status"]]
                    print(f"  - {s['skill']}: {zh}")
        return 0

    selected = [s.strip() for s in args.skills.split(",") if s.strip()] if args.skills else None

    if not args.target:
        detected = detect_targets()
        if not detected:
            msg = (
                "未在本机检测到 Antigravity / Claude Code / Codex / Cursor / .agents 目录。\n"
                "提示：可使用 --target custom --dir <你的skills目录> 手动指定，"
                "或直接使用 dist/bundles/ 网页版提示词与 offline/ 离线工具箱。"
            )
            if args.json:
                print(json.dumps({"detected": [], "message": msg}, ensure_ascii=False, indent=2))
            else:
                print(msg)
            return 0
        results = []
        try:
            for tname, tdir in detected:
                if args.uninstall:
                    if not args.dry_run and not args.yes:
                        print("卸载需要传入 --yes（或先用 --dry-run 预览）", file=sys.stderr)
                        return 2
                    results.append((tname, uninstall_skills(tdir, skills=selected, dry_run=args.dry_run)))
                else:
                    results.append((tname, install_skills(tdir, skills=selected, dry_run=args.dry_run)))
        except ValueError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 2

        if args.json:
            print(json.dumps([{"target": n, **r} for n, r in results], ensure_ascii=False, indent=2))
        else:
            for tname, r in results:
                if args.uninstall:
                    dry_tag = "（演练模式，未写入）" if r["dry_run"] else ""
                    print(f"[{tname}] 卸载完成{dry_tag}：移除 {len(r['removed'])} 个目录")
                else:
                    _print_install_summary(r, tname)
        return 0

    try:
        dest_root = resolve_dest(args.target, args.dir)
        if args.uninstall:
            if not args.dry_run and not args.yes:
                print("卸载需要传入 --yes（或先用 --dry-run 预览）", file=sys.stderr)
                return 2
            res = uninstall_skills(dest_root, skills=selected, dry_run=args.dry_run)
        else:
            res = install_skills(dest_root, skills=selected, dry_run=args.dry_run)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        if args.uninstall:
            dry_tag = "（演练模式，未写入）" if res["dry_run"] else ""
            print(f"卸载完成{dry_tag}：目标 {res['target_dir']}，移除 {len(res['removed'])} 个目录")
            for p in res["removed"]:
                print(f"  - {p}")
        else:
            _print_install_summary(res, args.target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
