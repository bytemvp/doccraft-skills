#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build web-LLM single-file prompts and workflow bundles from skills/ and shared/."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent
LOCAL_ONLY_RE = re.compile(r"<!--\s*local-only\s*-->.*?<!--\s*/local-only\s*-->\s*", re.DOTALL)
FRONTMATTER_RE = re.compile(r"^---\r?\n.*?\r?\n---\r?\n?", re.DOTALL)


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def _clean_for_web(md_text: str) -> str:
    text = FRONTMATTER_RE.sub("", md_text, count=1)
    text = LOCAL_ONLY_RE.sub("", text)
    return text.strip()


def _read_skill_bundle(skill_dir: Path, *, include_refs: bool = True) -> str:
    parts: List[str] = [_clean_for_web((skill_dir / "SKILL.md").read_text(encoding="utf-8-sig"))]
    refs_dir = skill_dir / "references"
    if include_refs and refs_dir.is_dir():
        for ref_file in sorted(refs_dir.glob("*.md")):
            parts.append(_clean_for_web(ref_file.read_text(encoding="utf-8-sig")))
    return "\n\n---\n\n".join(p for p in parts if p)


def build_prompts(root: Path = ROOT, out_dir: Optional[Path] = None) -> Dict[str, object]:
    """Generate individual prompts and workflow bundles under out_dir."""
    target_dir = out_dir or (root / "dist")
    prompts_dir = target_dir / "prompts"
    bundles_dir = target_dir / "bundles"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    bundles_dir.mkdir(parents=True, exist_ok=True)

    guardrails = _clean_for_web((root / "shared" / "guardrails.md").read_text(encoding="utf-8-sig"))
    output_spec = _clean_for_web((root / "shared" / "output-spec.md").read_text(encoding="utf-8-sig"))

    skills_root = root / "skills"
    skill_dirs = sorted(p for p in skills_root.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())

    written_prompts: List[str] = []
    skill_texts: Dict[str, str] = {}
    for sdir in skill_dirs:
        body = _read_skill_bundle(sdir, include_refs=True)
        skill_texts[sdir.name] = body
        full_prompt = "\n\n---\n\n".join([
            f"# 角色与能力：{sdir.name}（网页大模型单技能提示词）",
            guardrails,
            output_spec,
            body,
        ]) + "\n"
        dest = prompts_dir / f"{sdir.name}.md"
        dest.write_text(full_prompt, encoding="utf-8")
        written_prompts.append(str(dest))

    bundles_spec = [
        ("公文全流程.md", "公文写作一站式合集（总控 + 起草 + 去AI味润色 + 六关核稿）", ["doc-router", "doc-draft", "doc-polish", "doc-review"]),
        ("标书全流程.md", "政企与信息化标书一站式合集（标书起草 + 去空话润色 + 封标审校）", ["doc-bid", "doc-polish", "doc-review"]),
    ]
    written_bundles: List[str] = []
    for fname, title, members in bundles_spec:
        sections = [f"# {title}", guardrails, output_spec]
        for m in members:
            if m in skill_texts:
                sections.append(skill_texts[m])
        dest = bundles_dir / fname
        dest.write_text("\n\n---\n\n".join(sections) + "\n", encoding="utf-8")
        written_bundles.append(str(dest))

    return {"prompts": written_prompts, "bundles": written_bundles}


def main(argv: Optional[Sequence[str]] = None) -> int:
    setup_console()
    parser = argparse.ArgumentParser(description="生成网页大模型单文件提示词与全流程合集")
    parser.add_argument("--out", type=Path, help="输出目录（默认 dist/）")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    args = parser.parse_args(argv)

    res = build_prompts(ROOT, out_dir=args.out)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"已生成单技能提示词 {len(res['prompts'])} 份、一站式合集 {len(res['bundles'])} 份。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
