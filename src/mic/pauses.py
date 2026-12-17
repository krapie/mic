"""Learn the auto-send wait from the pauses you actually make while dictating.

A "gap" is the silence between the end of one utterance and the start of the next one that
continued it. Only these durations and the resulting wait are stored, never audio or text.

Gaps longer than the current wait end in a send, so on their own the observed gaps would only
ever shrink the wait. The daemon therefore also reports speech that resumes right after an
automatic send (a cut-off), which pushes it back up.
"""

from __future__ import annotations

import json
from pathlib import Path

MIN_GAP_S = 0.2
MAX_GAP_S = 10.0  # longer means you stopped talking, not that you paused
RESUME_AFTER_SEND_S = 2.0  # speech this soon after an auto-send counts as a cut-off
CUTOFF_MAX_GAP_S = 6.0  # a longer silence before it was a new request, not a cut-off
STATE_VERSION = 2  # the wait now runs from the end of speech; older state does not apply
KEEP = 100  # recent gaps only, so old habits fade out
MIN_SAMPLES = 8
MIN_WAIT_S = 1.5
MAX_WAIT_S = 8.0
MARGIN_S = 0.3
STEP = 0.3  # fraction of the distance to the target covered per observation
SETTLED_S = 0.25  # converged: the last SETTLE_OVER values moved no more than this
SETTLE_OVER = 5
REOPEN_S = 0.5  # once converged, only a target this far off moves the value again


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    pos = (len(ordered) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


class Tuner:
    def __init__(self, configured_s: float, end_silence_s: float, path: Path | None = None):
        self.configured_s = configured_s
        self.end_silence_s = end_silence_s
        self.path = path
        self.wait_s = configured_s
        self.stt_s = 1.7  # running average of transcription time, which also delays a send
        self.gaps: list[float] = []
        self.history: list[float] = []
        self.converged = False
        self._load()

    def _load(self) -> None:
        if not self.path:
            return
        try:
            d = json.loads(self.path.read_text())
            if d.get("version") != STATE_VERSION:
                return
            self.gaps = [float(g) for g in d["gaps"]][-KEEP:]
            self.stt_s = float(d["stt_s"])
            # A changed config value is a fresh starting point chosen by the user.
            if d["configured_s"] == self.configured_s:
                self.wait_s = float(d["wait_s"])
                self.history = [float(v) for v in d["history"]]
                self.converged = bool(d["converged"])
        except (OSError, ValueError, KeyError, TypeError):
            pass  # no or unreadable state: start from the config

    def _save(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({
            "version": STATE_VERSION,
            "configured_s": self.configured_s, "wait_s": self.wait_s, "stt_s": round(self.stt_s, 2),
            "converged": self.converged, "history": self.history, "gaps": self.gaps,
        }))

    def stt_time(self, seconds: float) -> None:
        self.stt_s += 0.1 * (seconds - self.stt_s)

    def target(self) -> float:
        """A wait that outlasts 95% of your pauses. It runs from the end of your speech."""
        return min(MAX_WAIT_S, max(MIN_WAIT_S, percentile(self.gaps, 0.95) + MARGIN_S))

    def observe(self, gap: float) -> bool:
        """Record a gap and move the wait toward the target. True if the wait changed."""
        if not MIN_GAP_S <= gap <= MAX_GAP_S:
            return False
        self.gaps = (self.gaps + [round(gap, 2)])[-KEEP:]
        before = self.wait_s
        if len(self.gaps) >= MIN_SAMPLES:
            target = self.target()
            if not self.converged or abs(target - self.wait_s) > REOPEN_S:
                self.converged = False
                self.wait_s = round(self.wait_s + STEP * (target - self.wait_s), 2)
                self.history = (self.history + [self.wait_s])[-SETTLE_OVER:]
                self.converged = (
                    len(self.history) == SETTLE_OVER
                    and max(self.history) - min(self.history) <= SETTLED_S
                )
        self._save()
        return self.wait_s != before
