"""Words from the focused workspace (file and folder names) to bias Whisper toward them. Names only: file
contents are never read, and the words only go into the local speech model's prompt."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

_SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build", ".next", "target"}
_COMMON = {
    "index", "main", "test", "tests", "init", "readme", "license", "setup", "config", "utils", "util", "src",
    "lib", "app", "docs", "package", "lock", "types", "common", "base", "core", "data", "spec", "mock",
}
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_-]{2,28}|[가-힣]{2,12}")


def terms_from_paths(paths: list[str], root_name: str = "", limit: int = 30) -> list[str]:
    """Distinct, uncommon words from path parts. Shallow paths first, since they describe the project."""
    scored: dict[str, int] = {}
    if root_name:
        scored[root_name] = -1
    for path in paths:
        parts = Path(path).parts
        for depth, part in enumerate(parts):
            stem = part.rsplit(".", 1)[0] if depth == len(parts) - 1 else part
            for word in _WORD.findall(stem):
                if word.lower() in _COMMON or word.isdigit():
                    continue
                scored[word] = min(scored.get(word, depth), depth)
    ordered = sorted(scored, key=lambda w: (scored[w], len(w), w))
    seen_lower: set[str] = set()
    out = []
    for w in ordered:
        if w.lower() in seen_lower:
            continue
        seen_lower.add(w.lower())
        out.append(w)
        if len(out) >= limit:
            break
    return out


def list_paths(root: str, cap: int = 4000) -> list[str]:
    """Tracked files through git, else a shallow walk. Quick and bounded."""
    try:
        res = subprocess.run(["git", "-C", root, "ls-files"], capture_output=True, text=True, timeout=3)
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.splitlines()[:cap]
    except (OSError, subprocess.SubprocessError):
        pass
    found: list[str] = []
    base = Path(root)
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
        depth = len(Path(dirpath).relative_to(base).parts)
        if depth > 3:
            dirs[:] = []
            continue
        for f in files:
            found.append(str((Path(dirpath) / f).relative_to(base)))
            if len(found) >= cap:
                return found
    return found


def workspace_terms(root: str, limit: int = 30) -> list[str]:
    if not root or not os.path.isdir(root):
        return []
    return terms_from_paths(list_paths(root), Path(root).name, limit)
