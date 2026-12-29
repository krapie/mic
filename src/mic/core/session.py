"""One person's dictation session: the keyword machine plus the pause learning around it.

No audio, keyboard or clock: callers pass the text, when the speech started and ended, and the current
time. The desktop daemon and the HTTP service each keep one Session per user and apply the actions it
returns in their own way.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..config import Config
from .keywords import Action, Dictation
from .pauses import CUTOFF_MAX_GAP_S, RESUME_AFTER_SEND_S, Tuner


@dataclass
class Pause:
    """A silence the tuner looked at, for the log."""

    gap: float
    wait: float
    target: float
    cut_off: bool
    changed: bool
    samples: int
    converged: bool


@dataclass
class Outcome:
    actions: list[Action] = field(default_factory=list)
    pause: Pause | None = None
    dropped: bool = False  # thrown away: it was spoken before a force stop


class Session:
    def __init__(self, cfg: Config, tuner: Tuner | None = None):
        self.cfg = cfg
        self.dictation = Dictation(cfg.keywords)
        self.tuner = tuner
        self.prev_end: float | None = None  # when the previous utterance stopped
        self.auto_sent_at: float | None = None  # when the last automatic send happened
        self.stopped_at = 0.0  # utterances that ended before a force stop are thrown away

    @classmethod
    def with_tuning(cls, cfg: Config, state_file: Path | None) -> Session:
        """A session whose auto-send wait is learned from your pauses (stored in state_file)."""
        k = cfg.keywords
        tuner = None
        if k.auto_send_adaptive and k.auto_send_s > 0:
            tuner = Tuner(k.auto_send_s, cfg.audio.end_silence_ms / 1000, state_file)
            k.auto_send_s = tuner.wait_s
        return cls(cfg, tuner)

    def stt_time(self, seconds: float) -> None:
        if self.tuner:
            self.tuner.stt_time(seconds)

    def forget_gap(self) -> None:
        self.prev_end = self.auto_sent_at = None

    def note_submit(self, auto: bool, now: float) -> None:
        self.auto_sent_at = now if auto else None

    def force_stop(self, now: float) -> None:
        self.stopped_at = now
        self.dictation.buffer_nonempty = False  # unsent text stays where it is, unsent

    def feed(self, text: str, start: float | None, end: float | None, now: float) -> Outcome:
        """text: what was heard. start, end: when the speech began and stopped (one clock with now)."""
        d = self.dictation
        if d.soft_muted:  # nothing about it may be learned or kept
            return Outcome(d.feed(text, now=now))
        gap = None if start is None or self.prev_end is None else start - self.prev_end
        sent_at, self.auto_sent_at = self.auto_sent_at, None
        cut_off = (
            sent_at is not None and start is not None and start - sent_at <= RESUME_AFTER_SEND_S
            and gap is not None and gap <= CUTOFF_MAX_GAP_S
            and d.continues_sentence(text)
        )
        self.prev_end = end
        if end is not None and end <= self.stopped_at:
            return Outcome(dropped=True)
        # The auto-send wait runs from the end of your speech (end), overlapping the transcription.
        pending = d.buffer_nonempty
        actions = d.feed(text, now=now, spoke_at=end, started_at=start)
        # A pause counts only when this utterance added to text that was still waiting.
        continued = pending and any(a.kind == "type" for a in actions)
        pause = self._learn(gap, cut_off) if gap is not None and (continued or cut_off) else None
        return Outcome(actions, pause)

    def _learn(self, gap: float, cut_off: bool) -> Pause | None:
        if not self.tuner:
            return None
        changed = self.tuner.observe(gap)
        wait = self.tuner.wait_s
        self.cfg.keywords.auto_send_s = wait
        return Pause(gap, wait, self.tuner.target(), cut_off, changed, len(self.tuner.gaps), self.tuner.converged)

    def tick(self, now: float) -> list[Action]:
        return self.dictation.tick(now)
