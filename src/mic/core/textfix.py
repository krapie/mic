"""Small text fixes applied to what Whisper heard. Pure functions."""

from __future__ import annotations

import re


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
