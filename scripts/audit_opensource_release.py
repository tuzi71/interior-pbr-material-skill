#!/usr/bin/env python3
"""Open-source repository integrity & privacy checker.

Checks:
1. Required open-source files exist (README.md, LICENSE, SKILL.md, requirements.txt, scripts, references).
2. Zero leaked local user paths or cloud credentials/tokens.
3. Zero broken relative Markdown links across README.md, SKILL.md, and references/*.md.
4. Valid Python syntax for all .py files (and optional Node.js syntax check for .mjs).
"""
from __future__ import annotations

import ast
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parent.parent

REQUIRED_FILES = [
    "README.md",
    "LICENSE",
    "SKILL.md",
    "requirements.txt",
    "一键做材质.bat",
    "make_material.sh",
    "scripts/material_forge.py",
    "scripts/quick_forge.py",
    "scripts/kujiale_realtime_editor.mjs",
    "scripts/test_material_forge.py",
    "scripts/test_quick_forge.py",
    "references/doubao-and-ai-prompts.md",
    "references/pbr-interior-presets.md",
    "references/pbr-channel-recipes.md",
    "references/sketchup-pbr-workflow.md",
    "references/kujiale-upload-workflow.md",
]

FORBIDDEN_PATTERNS: List[Tuple[str, str]] = [
    ("windows_user_path", r"[A-Za-z]:\\Users\\"),
    ("unix_user_path", r"/Users/[A-Za-z0-9._-]+/"),
    ("aliyun_key_like", r"LTAI[A-Za-z0-9]{10,}"),
    ("sts_token_like", r"STS\.[A-Za-z0-9]{10,}"),
    ("generic_secret_token", r"sk-[A-Za-z0-9]{20,}"),
]

SELF_SCRIPT = Path(__file__).resolve()


def iter_text_files() -> List[Path]:
    exts = {".md", ".py", ".mjs", ".txt", ".bat", ".sh", ".json", ".yml", ".yaml"}
    files: List[Path] = []
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        if "__pycache__" in p.parts or "output" in p.parts or ".git" in p.parts or "runtime" in p.parts:
            continue
        if p.resolve() == SELF_SCRIPT:
            continue
        if p.suffix.lower() in exts or p.name == "LICENSE":
            files.append(p)
    return sorted(files)


def check_links(md_path: Path) -> List[str]:
    errors: List[str] = []
    text = md_path.read_text(encoding="utf-8")
    for m in re.finditer(r"!?\[[^\]]*\]\(([^)]+)\)", text):
        target = m.group(1).strip()
        if not target or target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        target_clean = target.split("#", 1)[0]
        resolved = (md_path.parent / target_clean).resolve()
        if not resolved.exists():
            errors.append(f"{md_path.relative_to(ROOT)} -> missing link target: {target}")
    return errors


def main() -> int:
    errors: List[str] = []

    for rel in REQUIRED_FILES:
        if not (ROOT / rel).exists():
            errors.append(f"Missing required file: {rel}")

    for p in iter_text_files():
        rel = p.relative_to(ROOT)
        text = p.read_text(encoding="utf-8", errors="ignore")
        for label, pat in FORBIDDEN_PATTERNS:
            for m in re.finditer(pat, text, flags=re.IGNORECASE):
                if rel.as_posix() in ("scripts/material_forge.py", "scripts/test_material_forge.py"):
                    line_start = text.rfind("\n", 0, m.start()) + 1
                    line_end = text.find("\n", m.end())
                    line_str = text[line_start : (len(text) if line_end == -1 else line_end)]
                    if any(tok in line_str for tok in ("r\"", "forbidden_patterns", "C:\\\\Users", "Users/Alice", "assert")):
                        continue
                line_no = text.count("\n", 0, m.start()) + 1
                errors.append(f"Forbidden [{label}] in {rel}:L{line_no}: {m.group(0)!r}")

        if p.suffix.lower() == ".md":
            errors.extend(check_links(p))
        elif p.suffix.lower() == ".py":
            try:
                ast.parse(text, filename=str(rel))
            except SyntaxError as exc:
                errors.append(f"Python syntax error in {rel}: {exc}")

    node_bin = shutil.which("node")
    mjs_path = ROOT / "scripts/kujiale_realtime_editor.mjs"
    if node_bin and mjs_path.exists():
        proc = subprocess.run([node_bin, "--check", str(mjs_path)], capture_output=True, text=True)
        if proc.returncode != 0:
            errors.append(f"Node syntax error in scripts/kujiale_realtime_editor.mjs: {proc.stderr.strip()}")

    if errors:
        print(f"AUDIT FAILED ({len(errors)} issues):")
        for e in errors:
            print(" -", e)
        return 1

    print(f"AUDIT PASS: {len(iter_text_files())} text files scanned, 0 leaks, 0 broken links, syntax OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
