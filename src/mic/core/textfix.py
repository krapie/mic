"""Small text fixes applied to what Whisper heard. Pure functions."""

from __future__ import annotations

import re
from difflib import SequenceMatcher


def apply_replacements(text: str, mapping: dict[str, str]) -> str:
    """Whole-word, case-insensitive replacements. Longer phrases win. Korean is matched without word edges."""
    for wrong in sorted(mapping, key=len, reverse=True):
        if not wrong.strip():
            continue
        pat = re.escape(wrong.strip())
        if wrong.isascii():
            pat = rf"(?<![\w]){pat}(?![\w])"
        text = re.sub(pat, lambda _m, r=mapping[wrong]: r, text, flags=re.IGNORECASE)
    return text


def edit(old: str, new: str) -> tuple[int, str]:
    """Turn old into new at the end of a text field: (how often to press backspace, what to type then)."""
    same = 0
    for a, b in zip(old, new, strict=False):
        if a != b:
            break
        same += 1
    return len(old) - same, new[same:]


def follow(shown: str, heard: str) -> str:
    """The next live text: keep what is on screen and take only the end from the newest result. The engine's
    results disagree about earlier words, and swapping those back and forth would flicker."""
    blocks = [b for b in SequenceMatcher(None, shown, heard, autojunk=False).get_matching_blocks() if b.size >= 2]
    if not blocks:
        return heard
    last = blocks[-1]
    rest = heard[last.b + last.size :]
    return shown[: last.a + last.size] + rest if rest else shown
