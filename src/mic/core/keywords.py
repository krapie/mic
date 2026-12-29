"""Keyword state machine. Pure logic: text in, actions out. No audio, no side effects."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..config import KeywordConfig

_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
# Korean particles Whisper often glues onto a name: "클로드야", "클로드님", and
# "클로드 이 함수" misheard as "클로드의 함수" (the particle is dropped from the prompt).
_WAKE_SUFFIXES = {"야", "아", "님", "씨", "의", "이"}
# What may follow a Korean editor command: "이전 세션으로 가 줘" (spaces removed before matching).
_COMMAND_TAIL = re.compile(r"(으?로)?(가|이동|전환|바꿔|열어)?(해)?(줘|주세요)?")


def norm_token(tok: str) -> str:
    return _PUNCT.sub("", tok.lower())


def _squash(text: str) -> str:
    return "".join(norm_token(text).split())


def _phrase_tokens(phrase: str) -> list[str]:
    return [t for t in (norm_token(w) for w in phrase.split()) if t]


_ORDINALS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "첫": 1, "한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9,
}
_NUM = r"(\d|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|one|two|three|four|five|six|seven|eight|nine)"
_SESSION_N = re.compile(
    rf"(?:(?:go to |switch to )?session {_NUM}|{_NUM} session|(\d)번 ?세션|세션 ?(\d)"
    rf"|(첫|한|두|세|네|다섯|여섯|일곱|여덟|아홉) ?번째 ?(?:세션)?)(?=\s|$|으로|로)"
)
_MENTION = re.compile(r"\b(?:at file|앳 파일|앳파일)\s+([\w./-]+(?:\s+(?:dot|닷)\s+\w+)*)", re.IGNORECASE)


def session_number(toks: list[str]) -> tuple[int, int, str] | None:
    """'second session', 'session 3', '두 번째 세션' at the start: (number, tokens used, what follows)."""
    said = " ".join(toks)
    m = _SESSION_N.match(said)
    if not m:
        return None
    word = next(g for g in m.groups() if g)
    n = int(word) if word.isdigit() else _ORDINALS.get(word)
    if not n:
        return None
    used = len(said[: m.end()].split())
    tail = "".join(said[m.end():].split())
    return n, used, tail


def mentions(text: str) -> str:
    """'at file daemon dot py' -> '@daemon.py'."""
    def one(m):
        return "@" + re.sub(r"\s+(?:dot|닷)\s+", ".", m.group(1), flags=re.IGNORECASE)
    return _MENTION.sub(one, text)


@dataclass
class Action:
    kind: str  # "type" | "submit" | "clear" | "mute" | "wake" | "undo" | "approval" | "interrupt" | "command"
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
        self._undo = by_len(cfg.undo_last)
        self._redirect = by_len(cfg.redirect)
        self._approvals = [
            (name, by_len(getattr(cfg, field)))
            for name, field in (("approve", "approve"), ("always", "approve_always"), ("deny", "deny"))
        ]
        self._pieces: list[str] = []  # what was typed since the last send, one entry per utterance
        self._cue = False  # the waiting text ends like a request
        self._timeout = cfg.active_timeout_s
        self.soft_muted = False
        self.commands_enabled = False  # set when a controller (VS Code extension) can run them
        # What the controller can do: "interrupt", "undo", "approval", "goto_session" and the editor command
        # names. A phrase for something it cannot do is typed as text. None = everything.
        self.supported: set[str] | None = None
        self._commands = [
            (name, by_len(getattr(cfg, name)))
            for name in ("next_session", "previous_session", "new_session", "next_window", "next_mode")
        ]

    # -- helpers ---------------------------------------------------------
    def _can(self, name: str) -> bool:
        return self.supported is None or name in self.supported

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

    def _type(self, text: str, cue: bool = False) -> Action:
        if not self.buffer_nonempty:
            self._pieces = []
        out = (" " + text) if self.buffer_nonempty else text
        self.buffer_nonempty = True
        self._pieces.append(out)
        self._cue = cue
        return Action("type", out)

    def _has_cue(self, toks: list[str]) -> bool:
        last = toks[-1] if toks else ""
        return any(last == e if e.isascii() else last.endswith(e) for e in self.cfg.cue_endings)

    def after_submit(self, now: float) -> None:
        """Call when the waiting text was sent. Stay in conversation for a while, or go back to idle."""
        if not self.cfg.wake_required:
            return
        if self.cfg.conversation_s > 0:
            self._timeout = self.cfg.conversation_s
            self._last_activity = now
        else:
            self.active = False

    def continues_sentence(self, text: str) -> bool:
        """Speech that is neither addressed to us nor a control phrase."""
        pairs = self._pairs(text)
        if not pairs or self._strip_wake(pairs)[0]:
            return False
        toks = [n for _, n in pairs]
        groups = [self._send, self._send_alone, self._cancel, self._mute, self._unmute, self._stop, self._undo]
        groups += [p for _, p in self._approvals]
        return not any(self._equals(toks, p) for p in groups)

    # -- live text ---------------------------------------------------------
    def live_text(self, text: str, started_at: float, wake: list[str]) -> str | None:
        """What to show of an unfinished utterance, without changing any state. None: it is not addressed
        to us. "": nothing yet, because it may still turn out to be the wake phrase or a control phrase.
        wake: extra spellings, as the live engine writes the wake phrase differently from Whisper."""
        if self.soft_muted:
            return None
        said = _squash(text)
        wakes = sorted({_squash(p) for p in [*self.cfg.wake, *wake]} - {""}, key=len, reverse=True)
        body = text.strip()
        matched = next((w for w in wakes if said.startswith(w)), None)
        if matched:
            left = len(matched)
            for i, ch in enumerate(text):
                left -= len(_squash(ch))
                if left <= 0:
                    body = text[i + 1 :]
                    break
            body = body.lstrip(" ,.!?:;")
            first, _, rest = body.partition(" ")
            if norm_token(first) in _WAKE_SUFFIXES - {"이"}:  # "이" is usually the word "this"
                body = rest
        elif self.cfg.wake_required and (
            not self.active or started_at - self._last_activity > self._timeout
        ):
            return None
        elif any(w.startswith(said) for w in wakes):
            return ""
        return "" if self._maybe_control(body) else body

    def _maybe_control(self, body: str) -> bool:
        said = _squash(body)
        if len(said) < 2:
            return True
        groups = [self._send, self._send_alone, self._cancel, self._mute, self._stop, self._undo]
        if self.commands_enabled:
            groups += [p for _, p in self._approvals] + [p for _, p in self._commands]
            n = session_number([n for _, n in self._pairs(body)])
            if (n and len(n[2]) <= 6) or said in ("세션", "session"):
                return True
        for phrase in (p for g in groups for p in g):
            want = "".join(phrase)
            # Whole-utterance phrases, with room for an ending such as "열어줘".
            if want.startswith(said) or (said.startswith(want) and len(said) <= len(want) + 6):
                return True
        starts = ["".join(p) for p in self._redirect] + ["slash", "슬래시"]
        return any(w.startswith(said) or said.startswith(w) for w in starts)

    # -- main entry ------------------------------------------------------
    def feed(
        self, text: str, now: float = 0.0, spoke_at: float | None = None, started_at: float | None = None
    ) -> list[Action]:
        """now: when the text is ready. spoke_at: when the speech ended (earlier than now by the
        transcription time). started_at: when it began, so a long sentence does not run out the timeout."""
        pairs = self._pairs(text)
        if not pairs:
            return []

        began = now if started_at is None else started_at
        if self.cfg.wake_required and self.active and began - self._last_activity > self._timeout:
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
        if matched:
            self._timeout = self.cfg.active_timeout_s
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
        if self._can("interrupt") and self._is_command(toks, self._stop):
            self.buffer_nonempty = False  # whatever is still unsent must not go out after a stop
            actions.append(Action("interrupt"))
            return actions
        if self._equals(toks, self._cancel):
            self.buffer_nonempty = False
            actions.append(Action("clear"))
            return actions
        if self._can("undo") and self._is_command(toks, self._undo):
            if self.buffer_nonempty and self._pieces:
                self._pieces.pop()
                left = "".join(self._pieces)
                self.buffer_nonempty = bool(left)
                actions.append(Action("undo", left))
            return actions
        for k in (len(p) for p in self._redirect if self._can("interrupt")):
            if len(toks) > k and any(toks[:k] == p for p in self._redirect if len(p) == k):
                self.buffer_nonempty = False
                actions.append(Action("interrupt"))
                rest = rest[k:]
                toks = toks[k:]
                break

        if self.commands_enabled and not actions[-1:] == [Action("interrupt")]:
            for name, phrases in self._approvals:
                if self._can("approval") and self._is_command(toks, phrases):
                    actions.append(Action("approval", name))
                    return actions
            n = session_number(toks) if self._can("goto_session") else None
            if n:
                number, used, tail = n
                spoken = [o for o, _ in rest]
                if not tail or _COMMAND_TAIL.fullmatch(tail):
                    self.buffer_nonempty = False
                    return actions + [Action("command", f"goto_session:{number}")]
                if spoken[used - 1].endswith((",", ":")):  # "session 2, run the tests"
                    self.buffer_nonempty = False
                    actions.append(Action("command", f"goto_session:{number}"))
                    rest, toks = rest[used:], toks[used:]

        if self.commands_enabled and not actions[-1:] == [Action("interrupt")]:
            bare = toks[1:] if toks[:1] == ["please"] else toks
            bare = bare[:-1] if bare[-1:] == ["please"] else bare
            for name, phrases in self._commands:
                if self._can(name) and self._is_command(bare, phrases):
                    # Leave unsent text where it is: it must not be submitted into another session.
                    self.buffer_nonempty = False
                    actions.append(Action("command", name))
                    return actions

        if self._is_command(toks, self._send_alone):
            if self.buffer_nonempty:
                actions.append(Action("submit"))
            self.buffer_nonempty = False
            self.after_submit(now)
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
            self.after_submit(now)
            return actions

        text_out = mentions(self._join(rest))
        cue = self._has_cue(toks)
        if not self.buffer_nonempty and toks[0] in ("slash", "슬래시") and len(toks) > 1:
            text_out = "/" + self._join(rest[1:])
            cue = True  # a slash command needs Enter, not a long wait
        actions.append(self._type(text_out, cue))
        return actions

    def _send_at(self) -> float:
        """The wait runs from the end of your speech, not from when transcription finished, so the
        two overlap. The text still stays visible for a moment before it goes."""
        wait = self.cfg.auto_send_s
        if self._cue and self.cfg.auto_send_cue_s > 0:
            wait = min(wait, self.cfg.auto_send_cue_s)
        return max(self._speech_end + wait, self._text_at + self.cfg.auto_send_min_visible_s)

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
        self.after_submit(now)
        return [Action("submit", "auto")]

    def reset(self) -> None:
        self.buffer_nonempty = False
        self.active = not self.cfg.wake_required
