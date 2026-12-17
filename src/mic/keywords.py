"""Keyword state machine. Pure logic: text in, actions out. No audio, no side effects."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .config import KeywordConfig

_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
# Korean particles Whisper often glues onto a name: "클로드야", "클로드님", and
# "클로드 이 함수" misheard as "클로드의 함수" (the particle is dropped from the prompt).
_WAKE_SUFFIXES = {"야", "아", "님", "씨", "의", "이"}
# What may follow a Korean editor command: "이전 세션으로 가 줘" (spaces removed before matching).
_COMMAND_TAIL = re.compile(r"(으?로)?(가|이동|전환|바꿔|열어)?(해)?(줘|주세요)?")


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
        self._speech_end = 0.0  # when the last utterance stopped being spoken
        self._text_at = 0.0  # when its text appeared
        by_len = lambda phrases: sorted(  # noqa: E731
            (_phrase_tokens(p) for p in phrases if _phrase_tokens(p)), key=len, reverse=True
        )
        self._wake = by_len(cfg.wake)
        self._send = by_len(cfg.send)
        self._send_alone = by_len(cfg.send_alone)
        self._cancel = by_len(cfg.cancel)
        self._mute = by_len(cfg.mute)
        self._unmute = by_len(cfg.unmute)
        self._stop = by_len(cfg.stop)
        self.soft_muted = False
        self.commands_enabled = False  # set when a controller (VS Code extension) can run them
        self._commands = [
            (name, by_len(getattr(cfg, name)))
            for name in ("next_session", "previous_session", "new_session", "next_window")
        ]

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

    @staticmethod
    def _is_command(toks: list[str], phrases) -> bool:
        """Like _equals, but Korean spacing is loose and a short request ending is allowed."""
        said = "".join(toks)
        for phrase in phrases:
            want = "".join(phrase)
            if toks == phrase or (
                not want.isascii() and said.startswith(want) and _COMMAND_TAIL.fullmatch(said[len(want):])
            ):
                return True
        return False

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

    def continues_sentence(self, text: str) -> bool:
        """Speech that is neither addressed to us nor a control phrase."""
        pairs = self._pairs(text)
        if not pairs or self._strip_wake(pairs)[0]:
            return False
        toks = [n for _, n in pairs]
        return not any(self._equals(toks, p) for p in (self._send, self._send_alone, self._cancel, self._mute, self._unmute, self._stop))

    # -- main entry ------------------------------------------------------
    def feed(self, text: str, now: float = 0.0, spoke_at: float | None = None) -> list[Action]:
        """now: when the text is ready. spoke_at: when the speech ended (earlier than now by the transcription time)."""
        pairs = self._pairs(text)
        if not pairs:
            return []

        if (
            self.cfg.wake_required
            and self.active
            and now - self._last_activity > self.cfg.active_timeout_s
        ):
            self.active = False

        if self.soft_muted:
            # Ignore everything except "<wake> mic on". The wake phrase is always required here.
            matched, rest = self._strip_wake(pairs)
            if matched and self._is_command([n for _, n in rest], self._unmute):
                self.soft_muted = False
                return [Action("unmute")]
            return []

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
        self._text_at = now
        self._speech_end = now if spoke_at is None else spoke_at
        toks = [n for _, n in rest]
        if not toks:
            return actions  # wake phrase alone

        if self._is_command(toks, self._mute):
            soft = self.cfg.mute_mode == "soft"
            self.soft_muted = soft
            actions.append(Action("mute", "soft" if soft else ""))
            return actions
        if self._is_command(toks, self._stop):
            self.buffer_nonempty = False  # whatever is still unsent must not go out after a stop
            actions.append(Action("interrupt"))
            return actions
        if self._equals(toks, self._cancel):
            self.buffer_nonempty = False
            actions.append(Action("clear"))
            return actions

        if self.commands_enabled:
            bare = toks[1:] if toks[:1] == ["please"] else toks
            bare = bare[:-1] if bare[-1:] == ["please"] else bare
            for name, phrases in self._commands:
                if self._is_command(bare, phrases):
                    # Leave unsent text where it is: it must not be submitted into another session.
                    self.buffer_nonempty = False
                    actions.append(Action("command", name))
                    return actions

        if self._is_command(toks, self._send_alone):
            if self.buffer_nonempty:
                actions.append(Action("submit"))
            self.buffer_nonempty = False
            if self.cfg.wake_required:
                self.active = False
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

    def _send_at(self) -> float:
        """The wait runs from the end of your speech, not from when transcription finished, so the
        two overlap. The text still stays visible for a moment before it goes."""
        return max(self._speech_end + self.cfg.auto_send_s, self._text_at + self.cfg.auto_send_min_visible_s)

    def send_in(self, now: float) -> float | None:
        """Seconds until the waiting text is sent, or None when nothing is waiting."""
        if not self.buffer_nonempty or self.cfg.auto_send_s <= 0:
            return None
        return max(0.0, self._send_at() - now)

    def tick(self, now: float) -> list[Action]:
        """Call periodically while nothing is being said or transcribed. Auto-submits after a pause."""
        if not self.buffer_nonempty or self.cfg.auto_send_s <= 0:
            return []
        if now < self._send_at():
            return []
        self.buffer_nonempty = False
        if self.cfg.wake_required:
            self.active = False
        return [Action("submit", "auto")]

    def reset(self) -> None:
        self.buffer_nonempty = False
        self.active = not self.cfg.wake_required
