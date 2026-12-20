"""Claude Code hooks that tell mic when a permission prompt is open and when Claude finished.

Plain shell commands, so they cost almost nothing per tool call. mic reads two marker files in
~/.cache/mic. Installing is explicit (`mic hooks install`); nothing edits your settings by itself.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

MARK = "# mic-hook"
DIR = '"$HOME/.cache/mic"'
PENDING = f'{DIR}/permission-pending'
DONE = f'{DIR}/claude-done'
SETTINGS = Path.home() / ".claude" / "settings.json"


def _cmd(body: str) -> dict:
    return {"type": "command", "command": f"mkdir -p {DIR} && {body} {MARK}"}


def desired() -> dict[str, list[dict]]:
    clear = _cmd(f"rm -f {PENDING}")
    return {
        "Notification": [{"matcher": "permission_prompt", "hooks": [_cmd(f"date +%s > {PENDING}")]}],
        "PostToolUse": [{"hooks": [clear]}],
        "UserPromptSubmit": [{"hooks": [clear]}],
        "Stop": [{"hooks": [_cmd(f"rm -f {PENDING}; date +%s > {DONE}")]}],
    }


def _ours(entry: dict) -> bool:
    return any(MARK in (h.get("command") or "") for h in entry.get("hooks", []))


def install(settings: dict) -> dict:
    """Settings with the mic hooks added once. Everything else is kept as it was."""
    out = copy.deepcopy(settings)
    hooks = out.setdefault("hooks", {})
    for event, entries in desired().items():
        have = hooks.setdefault(event, [])
        if not any(_ours(e) for e in have):
            have.extend(entries)
    return out


def remove(settings: dict) -> dict:
    out = copy.deepcopy(settings)
    hooks = out.get("hooks", {})
    for event in list(hooks):
        hooks[event] = [e for e in hooks[event] if not _ours(e)]
        if not hooks[event]:
            del hooks[event]
    if not hooks:
        out.pop("hooks", None)
    return out


def load(path: Path) -> dict:
    return json.loads(path.read_text()) if path.is_file() else {}


def save(path: Path, settings: dict) -> Path | None:
    """Write settings, keeping a copy of the old file next to it. Returns the backup path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if path.is_file():
        backup = path.with_name(path.name + ".mic-backup")
        backup.write_text(path.read_text())
    path.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
    return backup
