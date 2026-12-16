"""Keyword state machine. Pure logic: text in, actions out. No audio, no side effects."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .config import KeywordConfig

_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
# Korean particles Whisper often glues onto a name: "클로드야", "클로드님", and
# "클로드 이 함수" misheard as "클로드의 함수" (the particle is dropped from the prompt).
_WAKE_SUFFIXES = {"야", "아", "님", "씨", "의", "이"}


def norm_token(tok: str) -> str:
    return _PUNCT.sub("", tok.lower())


def _phrase_tokens(phrase: str) -> list[str]:
    return [t for t in (norm_token(w) for w in phrase.split()) if t]


@dataclass
class Action:
    kind: str  # "type" | "submit" | "clear" | "mute" | "wake"
    text: str = ""


class Dictation:
    """Turns transcribed utterances into input actions.

    States: IDLE (waiting for a wake phrase) and ACTIVE (appending to the prompt).
    With wake_required=False the machine is effectively always ACTIVE.
    """

    def __init__(self, cfg: KeywordConfig):
        self.cfg = cfg
        self.active = not cfg.wake_required
        self.buffer_nonempty = False  # text we typed that has not been submitted yet
        self._last_activity = 0.0
        by_len = lambda phrases: sorted(  # noqa: E731
            (_phrase_tokens(p) for p in phrases if _phrase_tokens(p)), key=len, reverse=True
        )
        self._wake = by_len(cfg.wake)
        self._send = by_len(cfg.send)
        self._cancel = by_len(cfg.cancel)
        self._mute = by_len(cfg.mute)

    # -- helpers ---------------------------------------------------------
    @staticmethod
    def _pairs(text: str) -> list[tuple[str, str]]:
        pairs = []
        for orig in text.split():
            n = norm_token(orig)
            if n:
                pairs.append((orig, n))
        return pairs

    def _strip_wake(self, pairs):
        """Return (matched, remaining_pairs)."""
        toks = [n for _, n in pairs]
        for phrase in self._wake:
            k = len(phrase)
            if toks[:k] == phrase:
                return True, pairs[k:]
            # single-token phrase with a particle glued on: "클로드야"
            if k == 1 and toks and toks[0].startswith(phrase[0]):
                if toks[0][len(phrase[0]):] in _WAKE_SUFFIXES:
                    return True, pairs[1:]
        return False, pairs

    @staticmethod
    def _equals(toks: list[str], phrases) -> bool:
        return any(toks == p for p in phrases)

    def _trailing(self, toks: list[str]) -> int:
        """Length of the send phrase ending the utterance, or 0."""
        for phrase in self._send:
            k = len(phrase)
            if len(toks) >= k and toks[-k:] == phrase:
                return k
        return 0

    def _join(self, pairs) -> str:
        text = " ".join(o for o, _ in pairs).strip()
        return text.rstrip(",;:").strip()

    def _type(self, text: str) -> Action:
        out = (" " + text) if self.buffer_nonempty else text
        self.buffer_nonempty = True
        return Action("type", out)

    # -- main entry ------------------------------------------------------
    def feed(self, text: str, now: float = 0.0) -> list[Action]:
        pairs = self._pairs(text)
        if not pairs:
            return []

        if (
            self.cfg.wake_required
            and self.active
            and now - self._last_activity > self.cfg.active_timeout_s
        ):
            self.active = False

        actions: list[Action] = []
        matched, rest = self._strip_wake(pairs)
        if self.cfg.wake_required and not self.active:
            if not matched:
                return []  # ignored: not addressed to us
            self.active = True
            actions.append(Action("wake"))
        elif matched and not self.cfg.wake_required:
            pass  # wake phrase is optional in always-on mode; still stripped
        elif matched:
            actions.append(Action("wake"))
        else:
            rest = pairs

        self._last_activity = now
        toks = [n for _, n in rest]
        if not toks:
            return actions  # wake phrase alone

        if self._equals(toks, self._mute):
            actions.append(Action("mute"))
            return actions
        if self._equals(toks, self._cancel):
            self.buffer_nonempty = False
            actions.append(Action("clear"))
            return actions

        k = self._trailing(toks)
        if k and (self.cfg.send_mode != "own_utterance" or k == len(toks)):
            body = rest[: len(rest) - k]
            text_out = self._join(body)
            if text_out:
                actions.append(self._type(text_out))
            if self.buffer_nonempty:
                actions.append(Action("submit"))
            self.buffer_nonempty = False
            if self.cfg.wake_required:
                self.active = False
            return actions

        actions.append(self._type(self._join(rest)))
        return actions

    def tick(self, now: float) -> list[Action]:
        """Call periodically while nothing is being said or transcribed. Auto-submits after a pause."""
        if not self.buffer_nonempty or self.cfg.auto_send_s <= 0:
            return []
        if now - self._last_activity < self.cfg.auto_send_s:
            return []
        self.buffer_nonempty = False
        if self.cfg.wake_required:
            self.active = False
        return [Action("submit", "auto")]

    def reset(self) -> None:
        self.buffer_nonempty = False
        self.active = not self.cfg.wake_required
