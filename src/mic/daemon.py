"""The always-on loop: mic -> VAD -> segmenter -> Whisper -> keyword machine -> injector."""

from __future__ import annotations

import fcntl
import json
import os
import queue
import signal
import sys
import threading
import time
from pathlib import Path

import numpy as np

from .config import Config
from .core.keywords import Action
from .core.pauses import Tuner
from .core.segmenter import CHUNK_BYTES, CHUNK_SAMPLES, SAMPLE_RATE, Segmenter
from .core.session import Session
from .core.textfix import apply_replacements, edit, follow
from .injector import InjectError, make_injector
from .live import LiveError, LiveStream, helper_path
from .micuse import MicUse
from .stt import make_transcriber, pcm16_to_float32, rms
from .vocab import workspace_terms

STATE_DIR = Path(os.environ.get("MIC_STATE_DIR") or Path.home() / ".cache" / "mic")
ALREADY_RUNNING = 75  # exit code: another mic daemon holds the lock
EVENT_PREFIX = "@@mic "  # events mode: one JSON object per stdout line after this prefix
PID_FILE = STATE_DIR / "daemon.pid"
PERMISSION_FILE = STATE_DIR / "permission-pending"  # written by the Claude Code hook (see hooks.py)
PERMISSION_MAX_AGE_S = 15 * 60

def log(msg: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


def resolve_device(spec: str):
    if not spec:
        return None
    return int(spec) if spec.isdigit() else spec


class InputWatch:
    """Notices a microphone that stopped delivering sound: no chunks at all (the device went away) or
    only exact zeros (macOS sends those when the app has no microphone permission)."""

    def __init__(self, gone_s: float = 4.0, silent_s: float = 10.0):
        self.gone_s = gone_s  # no chunks this long: the stream is dead
        self.silent_s = silent_s  # exact zeros this long (a real microphone always has some noise)
        self.ok = True
        self.reason = ""
        self._last_chunk: float | None = None
        self._last_sound: float | None = None

    def reset(self, now: float) -> None:
        """The stream (re)started: give it a fresh grace period."""
        self._last_chunk = self._last_sound = now

    def feed(self, chunk: bytes, now: float) -> tuple[bool, str] | None:
        self._last_chunk = now
        if any(chunk):
            self._last_sound = now
        return self._check(now)

    def idle(self, now: float) -> tuple[bool, str] | None:
        return self._check(now)

    def _check(self, now: float) -> tuple[bool, str] | None:
        if self._last_chunk is None:
            return None
        if now - self._last_chunk >= self.gone_s:
            ok, reason = False, "no_audio"
        elif self._last_sound is None or now - self._last_sound >= self.silent_s:
            ok, reason = False, "silent"
        else:
            ok, reason = True, ""
        if (ok, reason) == (self.ok, self.reason):
            return None
        self.ok, self.reason = ok, reason
        return ok, reason


def input_device_name(sd, spec) -> str:
    try:
        return str(sd.query_devices(spec, "input")["name"])
    except Exception:
        return ""


class WindowNotFocused(InjectError):
    """The editor window is not focused. Expected and harmless, so it makes no noise."""


class Daemon:
    def __init__(self, cfg: Config, dry_run: bool = False, events: bool = False):
        self.cfg = cfg
        self.dry_run = dry_run
        self.events = events
        # Events mode: a controller (the VS Code extension) reads events on stdout and sends
        # commands on stdin. It focuses the Claude input itself, so the key-based focus hack is off.
        self._window_focused: bool | None = None
        self._emit_lock = threading.Lock()
        if events:
            cfg.output.focus_keys = []
            # The default (Ctrl+U) is for terminals. A VS Code chat input needs select all + delete.
            if cfg.output.clear_keys == ["ctrl+u"] and not cfg.output.tmux_target:
                cfg.output.clear_keys = ["cmd+a", "backspace"]
        self.session = Session(cfg)
        self.dictation = self.session.dictation
        self.dictation.commands_enabled = events
        self.transcriber = make_transcriber(cfg.stt)
        self.injector = None if dry_run else make_injector(cfg.output)
        self.muted = threading.Event()
        self._claude_listens = False  # a Claude voice call or dictation has the microphone
        self._paused_for_claude = False  # and we muted ourselves because of it
        self._unmuted = threading.Event()
        self._unmuted.set()
        # (audio, speech start, speech end)
        self._utterances: queue.Queue[tuple[bytes, float, float, int | None] | None] = queue.Queue()
        # Live text (guarded by _lock). Only the oldest unfinished utterance is on screen, so its text is
        # always at the end of the input and can be corrected with backspace.
        self.live: LiveStream | None = None
        self._live_open: dict[int, float] = {}  # utterance id -> speech start, oldest first
        self._live_text: dict[int, str] = {}  # the newest live text per open utterance
        self._live_typed = ""  # what is on screen and not yet replaced by Whisper's text
        self._live_wake = threading.Event()
        self._live_focused = 0.0  # when the input was last asked to take the focus for live text
        self._live_shown: list[float] = []  # when this utterance's text changed on screen, for the log
        self._spoke_end: float | None = None  # end of the speech behind the text being typed
        self._last_stt_s = 0.0
        self._pending = 0  # utterances queued or being transcribed
        self._speaking = False
        self._unfocused_logged = False  # say it once per focus loss, not for every sentence in the room
        self._workspace = ""
        self._lock = threading.Lock()  # guards dictation state, counters and the injector
        self._stop = threading.Event()

    # The session owns these; the daemon and its tests reach them through here.
    @property
    def tuner(self) -> Tuner | None:
        return self.session.tuner

    @tuner.setter
    def tuner(self, tuner: Tuner | None) -> None:
        self.session.tuner = tuner

    @property
    def _prev_end(self) -> float | None:
        return self.session.prev_end

    @property
    def _auto_sent_at(self) -> float | None:
        return self.session.auto_sent_at

    # -- events and control (VS Code extension) --------------------------
    def emit(self, event: str, **data) -> None:
        if not self.events:
            return
        with self._emit_lock:
            print(EVENT_PREFIX + json.dumps({"event": event, **data}, ensure_ascii=False), flush=True)

    def _activity(self, phase: str) -> None:
        """For the status bar: hearing, transcribing, heard (it was meant for us) or idle."""
        if self._window_focused is False:
            phase = "idle"
        elif phase == "idle" and self._speaking:
            return  # an earlier utterance finished while the next one is already being spoken
        self.emit("activity", phase=phase)

    def _before_inject(self, quick: bool = False, wait: float | None = None) -> None:
        """Events mode: refuse when the editor window is not focused, and let the controller
        focus the Claude input before we type."""
        if not self.events:
            return
        if self._window_focused is False:
            raise WindowNotFocused("VS Code is not the focused window; nothing was typed")
        self.emit("inject")
        # Enter follows text typed a moment ago, so the input is already focused: wait less.
        if wait is None:
            wait = min(self.cfg.output.pre_inject_s, 0.1) if quick else self.cfg.output.pre_inject_s
        time.sleep(wait)

    def handle_control(self, line: str) -> None:
        cmd, _, arg = line.strip().partition(" ")
        if cmd == "mute" and not self.muted.is_set():
            self.toggle_mute()
        elif cmd == "unmute" and self.muted.is_set():
            self.toggle_mute()
        elif cmd == "toggle":
            self.toggle_mute()
        elif cmd == "window":
            self._window_focused = arg.strip() == "1"
        elif cmd == "workspace":
            self.set_workspace(arg.strip())
        elif cmd == "forcestop":
            self.force_stop()
        elif cmd == "cancel":
            with self._lock:
                if self.dictation.buffer_nonempty:
                    self.dictation.buffer_nonempty = False
                    self._apply([Action("clear")])
        elif cmd == "send":
            with self._lock:
                if self.dictation.buffer_nonempty:
                    self.dictation.buffer_nonempty = False
                    self._apply([Action("submit")])
                    self.dictation.after_submit(time.time())
        elif cmd == "quit":
            self._stop.set()

    def set_workspace(self, path: str) -> None:
        """The focused window's folder: its file names help Whisper hear your project's words."""
        if not self.cfg.stt.workspace_vocab or path == self._workspace:
            return
        self._workspace = path
        terms = workspace_terms(path, self.cfg.stt.workspace_vocab_limit)
        self.transcriber.vocab = terms
        if terms:
            log(f"📖 vocabulary from {Path(path).name}: {', '.join(terms[:8])}{' ...' if len(terms) > 8 else ''}")

    @staticmethod
    def permission_pending() -> bool:
        try:
            return time.time() - PERMISSION_FILE.stat().st_mtime < PERMISSION_MAX_AGE_S
        except OSError:
            return False

    def _approval(self, choice: str) -> None:
        out = self.cfg.output
        if out.approval_needs_hook and not self.permission_pending():
            log("✗ approval ignored: Claude Code is not asking for permission "
                "(if it is, run `mic hooks install` once and restart your sessions)")
            return
        key = {"approve": out.approve_key, "always": out.approve_always_key, "deny": out.deny_key}[choice]
        log(f"✔ {choice}: pressing {key}")
        if choice == "deny":
            self.emit("interrupting")
        if self.injector:
            self._before_inject()
            self.injector.press(key)
        PERMISSION_FILE.unlink(missing_ok=True)
        self.emit("approval", choice=choice)

    def _control_loop(self) -> None:
        for line in sys.stdin:
            self.handle_control(line)
        self._stop.set()  # stdin closed: the controller is gone, do not linger with an open mic

    def claude_listens(self, listens: bool) -> None:
        """Both of us would hear the same words. Step aside, and come back only if we stepped aside."""
        if listens == self._claude_listens:
            return
        self._claude_listens = listens
        if listens and not self.muted.is_set() and not self.dictation.soft_muted:
            log("⏸  Claude is using the microphone (voice call or dictation)")
            self.toggle_mute()
            self._paused_for_claude = True
            self.emit("state", muted=True, by="claude")
        elif not listens and self._paused_for_claude and self.muted.is_set():
            log("▶  Claude is done with the microphone")
            self.toggle_mute()

    def _watch_claude(self) -> None:
        try:
            use = MicUse()
        except (OSError, AttributeError) as e:
            log(f"✗ cannot tell when Claude uses the microphone: {e}")
            return
        while not self._stop.wait(1.0):
            self.claude_listens(use.claude_listens())

    def toggle_mute(self, *_args) -> None:
        self._paused_for_claude = False  # whoever else toggles decides from here on
        if self.dictation.soft_muted:  # soft mute: toggling means "listen again"
            self.dictation.soft_muted = False
            log("🎙  unmuted (soft mute off)")
            self.emit("state", muted=False)
            return
        if self.muted.is_set():
            self.muted.clear()
            self._unmuted.set()
            log("🎙  unmuted")
            self.emit("state", muted=False)
        else:
            self.muted.set()
            self._unmuted.clear()
            log("🔇 muted (microphone stream stopped)")
            self.emit("state", muted=True)

    def force_stop(self) -> None:
        """Esc in the editor: nothing gets sent any more and the microphone goes off."""
        with self._lock:
            self.session.force_stop(time.time())
            # Leave what is on screen: you may already be typing, so no more backspaces.
            self._live_typed = ""
            self._live_open.clear()
            self._live_text.clear()
        log("⏹  force stop")
        if not self.muted.is_set():
            self.toggle_mute()
        self.emit("cleared")

    # -- live text ---------------------------------------------------------
    def _start_live(self) -> None:
        if not self.cfg.live.enabled:
            return
        try:
            self.live = LiveStream(helper_path(STATE_DIR), self.cfg.live.locale, self.cfg.live.lanes,
                                   self._on_live, self._live_failed)
        except (LiveError, OSError, ValueError) as e:
            log(f"✗ live text is off: {e}")
            return
        threading.Thread(target=self._live_loop, daemon=True).start()
        log(f"live text: on ({self.cfg.live.locale})")

    def _live_failed(self, why: str) -> None:
        self.live = None  # dictation goes on without it
        log(f"✗ live text is off: {why}")

    def _on_live(self, uid: int, text: str) -> None:
        # No _lock here: typing holds it, and the newest text should be waiting when that is over.
        self._live_text[uid] = text
        self._live_wake.set()

    def _live_loop(self) -> None:
        while not self._stop.is_set():
            if not self._live_wake.wait(0.5):
                continue
            self._live_wake.clear()
            with self._lock:
                self._show_live()

    def _live_begin(self, audio: bytes, start: float) -> int | None:
        live = self.live
        if live is None or self._window_focused is False or self.dictation.soft_muted:
            return None
        uid = live.begin(audio)
        with self._lock:
            self._live_open[uid] = start
        return uid

    def _live_done(self, uid: int | None) -> None:
        """The utterance is over and handled: whatever live text is left was not meant to stay."""
        if uid is None:
            return
        with self._lock:
            if next(iter(self._live_open), None) == uid:
                try:
                    self._retract_live()
                except InjectError as e:
                    log(f"✗ live text left in the input: {e}")
                if self.injector:
                    self.injector.release()
                if self._live_shown:
                    first = self._live_shown[0] - self._live_open[uid]
                    log(f"⏱  live: first words {first:.1f}s after you began, {len(self._live_shown)} updates")
                self._live_shown = []
                self._live_focused = 0.0
            self._live_open.pop(uid, None)
            for old in [k for k in list(self._live_text) if k <= uid]:
                self._live_text.pop(old, None)
        self._live_wake.set()  # the next utterance may be waiting for its turn

    def _show_live(self) -> None:
        uid = next(iter(self._live_open), None)
        text = self._live_text.get(uid) if uid is not None else None
        if not text or self._window_focused is False or self.muted.is_set():
            return
        body = self.dictation.live_text(text, self._live_open[uid], self.cfg.live.wake)
        if body is None:
            return
        if self.events and not self._live_focused:
            self.emit("inject")  # it is for us: get the input ready while the first words come in
            self._live_focused = time.time()
        if not body:
            return
        space = " " if self.dictation.buffer_nonempty else ""
        want = space + follow(self._live_typed[len(space):], body)
        if want == self._live_typed:
            return
        try:
            self._replace_live(want)
            self._live_shown.append(time.time())
        except WindowNotFocused:
            pass
        except InjectError as e:
            self._live_open.pop(uid)  # do not try again for this sentence
            self._live_typed = ""
            log(f"✗ {e}")

    def _replace_live(self, want: str) -> None:
        backspaces, text = edit(self._live_typed, want)
        if self.injector and (backspaces or text):
            if self._live_focused:
                # Asked for the focus before the first words; after that a short moment is enough.
                ready = self._live_focused + self.cfg.output.pre_inject_s - time.time()
                self._before_inject(wait=max(ready, min(self.cfg.output.pre_inject_s, 0.05)))
            else:
                self._before_inject()
            self.injector.replace(backspaces, text)
        self._live_typed = want

    def _retract_live(self) -> None:
        if not self._live_typed:
            return
        try:
            self._replace_live("")
        finally:
            self._live_typed = ""  # if it failed, the text stays; never press backspace for it later

    # -- actions ---------------------------------------------------------
    def _apply(self, actions) -> None:
        for a in actions:
            try:
                if a.kind in ("submit", "clear", "undo", "interrupt", "command", "approval"):
                    self._retract_live()
                if a.kind == "wake":
                    self.emit("wake")
                elif a.kind == "mute":
                    if a.text == "soft":
                        log("🔇 soft-muted: only 'Hey Claude, mic on' is heard now")
                        self.emit("state", muted=True, soft=True)
                    elif not self.muted.is_set():
                        self.toggle_mute()
                elif a.kind == "command":
                    log(f"⚙  {a.text.replace('_', ' ')}")
                    if a.text == "next_window":
                        if self._window_focused is False:
                            raise WindowNotFocused("VS Code is not the focused window")
                        if self.injector:
                            self.injector.press("cmd+`")
                    elif a.text == "next_mode":
                        if self._window_focused is False:
                            raise WindowNotFocused("VS Code is not the focused window")
                        if self.injector:
                            self._before_inject()
                            self.injector.press("shift+tab")
                    self.emit("command", name=a.text)
                    if a.text.startswith("goto_session:"):
                        time.sleep(0.4)  # let the other tab take focus before anything is typed
                elif a.kind == "unmute":
                    log("🎙  unmuted by voice")
                    self.emit("state", muted=False)
                elif a.kind == "type":
                    log(f"⌨  type: {a.text!r}" if self.cfg.ui.log_transcripts else "⌨  type")
                    if self._live_typed:
                        self._replace_live(a.text)
                        self._live_typed = ""  # final now
                    elif self.injector:
                        self._before_inject()
                        self.injector.type(a.text)
                    if self._spoke_end is not None:
                        log(f"⏱  typed {time.time() - self._spoke_end:.1f}s after you stopped "
                            f"(stt {self._last_stt_s:.1f}s)")
                    self.emit("typed", text=a.text if self.cfg.ui.log_transcripts else "",
                              pending_s=self._send_in())
                elif a.kind == "submit":
                    log("↵  submit (auto, after pause)" if a.text == "auto" else "↵  submit")
                    if self.injector:
                        self._before_inject(quick=True)
                        self.injector.submit()
                    if self._spoke_end is not None:
                        log(f"⏱  sent {time.time() - self._spoke_end:.1f}s after you stopped "
                            f"(wait {self.cfg.keywords.auto_send_s:.1f}s)")
                    self.session.note_submit(a.text == "auto", time.time())
                    self.emit("submitted", auto=a.text == "auto")
                elif a.kind == "interrupt":
                    log("⏹  stop (Esc)")
                    self.emit("interrupting")  # so the controller does not take our own Esc for yours
                    if self.injector:
                        self._before_inject()
                        self.injector.interrupt()
                    self.emit("cleared")  # also ends the controller's send countdown
                elif a.kind == "approval":
                    self._approval(a.text)
                elif a.kind == "undo":
                    log("⌫  undo last sentence")
                    if self.injector:
                        self._before_inject()
                        self.injector.clear(self.cfg.output.clear_keys)
                        if a.text:
                            self.injector.type(a.text)
                    if a.text:
                        self.emit("typed", text="", pending_s=self._send_in())
                    else:
                        self.emit("cleared")
                elif a.kind == "clear":
                    log("⌫  clear input")
                    if self.injector:
                        self._before_inject()
                        self.injector.clear(self.cfg.output.clear_keys)
                    self.emit("cleared")
            except InjectError as e:
                self.dictation.buffer_nonempty = False  # nothing was delivered
                self._live_typed = ""
                log(f"✗ {e}")
                if not isinstance(e, WindowNotFocused):
                    self.emit("error", message=str(e))

    # -- STT worker ------------------------------------------------------
    def _worker(self) -> None:
        while True:
            item = self._utterances.get()
            if item is None:
                return
            heard = False
            try:
                heard = self._process(*item[:3])
            finally:
                self._live_done(item[3])
                with self._lock:
                    self._pending -= 1
                self._activity("heard" if heard else "idle")

    def _send_in(self) -> float:
        left = self.dictation.send_in(time.time())
        return self.cfg.keywords.auto_send_s if left is None else round(left, 1)

    def _log_pause(self, pause) -> None:
        log(f"⏱  pause {pause.gap:.1f}s (wait {pause.wait:.1f}s, target {pause.target:.1f}s)")
        if pause.cut_off:
            log(f"⏱  sent too early: you resumed after {pause.gap:.1f}s")
        if pause.changed:
            log(f"⏱  auto-send wait -> {pause.wait:.2f}s "
                f"({pause.samples} pauses{', converged' if pause.converged else ''})")
            self.emit("tuned", auto_send_s=pause.wait, samples=pause.samples, converged=pause.converged)

    def _log_ignored(self, why: str) -> None:
        if not self.dictation.soft_muted:
            log(f"🚫 ignored: {why}")

    def _process(self, pcm: bytes, start: float | None = None, end: float | None = None) -> bool:
        """True if the utterance led to an action, i.e. it was meant for us."""
        if self.events and self._window_focused is False:
            self.session.forget_gap()
            self.emit("ignored", reason="unfocused")  # so the status bar can say why nothing happened
            if not self._unfocused_logged:
                self._unfocused_logged = True
                log("🚫 ignored: VS Code is not the focused window (logged once until it is)")
            return False  # editor not focused: nothing could be typed anyway, so do not even transcribe
        self._unfocused_logged = False
        audio = pcm16_to_float32(pcm)
        level = rms(audio)
        if level < self.cfg.audio.min_rms:
            self._log_ignored(f"too quiet ({level:.4f}, audio.min_rms is {self.cfg.audio.min_rms})")
            return False
        t0 = time.time()
        try:
            text = self.transcriber.transcribe(audio)
        except Exception as e:  # keep the daemon alive on a bad utterance
            log(f"✗ transcription failed: {e}")
            return False
        dt = time.time() - t0
        self._last_stt_s = dt
        self.session.stt_time(dt)
        text = apply_replacements(text, self.cfg.stt.replacements)
        if not text:
            self._log_ignored(getattr(self.transcriber, "skipped", "") or "no words recognised")
            return False
        if self.dictation.soft_muted:  # keep what was said out of the log and the events
            with self._lock:
                actions = self.session.feed(text, start, end, time.time()).actions
                self._apply(actions)
            return bool(actions)
        shown = text if self.cfg.ui.log_transcripts else "(hidden)"
        log(f"👂 [{len(audio) / SAMPLE_RATE:.1f}s audio, {dt:.2f}s stt] {shown}")
        self.emit("heard", text=shown, stt_s=round(dt, 2))
        if self.transcriber.unsure and self.cfg.ui.log_transcripts:
            log("⚠  unsure: " + ", ".join(f"{w} ({p:.0%})" for w, p in self.transcriber.unsure))
        with self._lock:
            # Whisper has spoken: do not show this utterance's live text again.
            self._live_text.pop(next(iter(self._live_open), None), None)
            out = self.session.feed(text, start, end, time.time())
            if out.dropped:
                self._log_ignored("spoken before the force stop")
                return False  # force stopped while this was being transcribed
            if not out.actions and not self.dictation.active:
                self._log_ignored("no wake phrase, and the time to keep talking without it was over")
            if end is not None and any(a.kind == "type" for a in out.actions):
                self._spoke_end = end
            if out.pause:
                self._log_pause(out.pause)
            self._apply(out.actions)
        return bool(out.actions)

    def _auto_send_tick(self, in_speech: bool) -> None:
        """Submit pending text after a pause, but never while someone is speaking or transcribing."""
        if in_speech or self.cfg.keywords.auto_send_s <= 0:
            return
        with self._lock:
            if self._pending == 0:
                self._apply(self.dictation.tick(time.time()))

    # -- main loop -------------------------------------------------------
    def run(self) -> int:
        import sounddevice as sd
        from pysilero_vad import SileroVoiceActivityDetector

        STATE_DIR.mkdir(parents=True, exist_ok=True)
        # One daemon per user: two open microphones would both type into the same chat.
        self._lock_fh = open(STATE_DIR / "daemon.lock", "w")
        try:
            fcntl.flock(self._lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log("✗ another mic daemon is already running; exiting")
            self.emit("already_running")
            return ALREADY_RUNNING
        PID_FILE.write_text(str(os.getpid()))
        k = self.cfg.keywords
        if k.auto_send_adaptive and k.auto_send_s > 0:
            self.tuner = Tuner(k.auto_send_s, self.cfg.audio.end_silence_ms / 1000, STATE_DIR / "tuning.json")
            k.auto_send_s = self.tuner.wait_s
        signal.signal(signal.SIGUSR1, self.toggle_mute)
        signal.signal(signal.SIGTERM, lambda *_: self._stop.set())
        self._start_hotkey()

        log(f"loading model {self.cfg.stt.model} ...")
        self.transcriber.warm_up()
        vad = SileroVoiceActivityDetector()
        a = self.cfg.audio
        seg = Segmenter(a.vad_threshold, a.vad_release, a.end_silence_ms, a.min_speech_ms, a.preroll_ms, a.max_utterance_s)
        threading.Thread(target=self._worker, daemon=True).start()
        self._start_live()
        if a.pause_for_claude:
            threading.Thread(target=self._watch_claude, daemon=True).start()
        live_id: int | None = None  # the utterance being spoken, when it is shown live

        raw: queue.Queue[bytes] = queue.Queue()

        def callback(indata, frames, time_info, status):
            raw.put(bytes(indata))

        stream = sd.RawInputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="int16",
            blocksize=CHUNK_SAMPLES, device=resolve_device(a.device), callback=callback,
        )
        mode = "dry-run (no typing)" if self.dry_run else type(self.injector).__name__
        log(f"ready. output={mode} wake={k.wake[:2]} send={k.send[:2]} auto_send={k.auto_send_s}s (SIGUSR1 / `mic toggle` mutes)")
        if self.injector and type(self.injector).__name__ == "PasteInjector":
            from .injector import accessibility_trusted

            if not accessibility_trusted():
                log("✗ Accessibility permission missing: paste mode cannot press keys. "
                    "Grant it to the app that launched this (System Settings, Privacy & Security, Accessibility).")
        if self.events:
            threading.Thread(target=self._control_loop, daemon=True).start()
        device = input_device_name(sd, resolve_device(a.device))
        if device:
            log(f"microphone: {device}")
        watch = InputWatch()
        stream.start()
        watch.reset(time.time())
        self.emit("ready", muted=False, wake=k.wake[:1], send=k.send[:1], auto_send_s=k.auto_send_s, device=device)
        speech_start = 0.0

        def check_input(change: tuple[bool, str] | None) -> None:
            if change is None:
                return
            ok, reason = change
            if ok:
                log("🎙  microphone input is back")
            elif reason == "silent":
                log("✗ the microphone sends only silence: check System Settings, Privacy & Security, Microphone")
            else:
                log("✗ no audio from the microphone: was the device unplugged or switched?")
            self.emit("input", ok=ok, reason=reason)

        try:
            while not self._stop.is_set():
                if self.muted.is_set():
                    stream.stop()
                    seg.flush()
                    if self.live:
                        self.live.drop()
                    self._live_done(live_id)
                    live_id = None
                    self._speaking = False
                    vad.reset()
                    while self.muted.is_set() and not self._stop.is_set():
                        self._unmuted.wait(0.5)
                    stream.start()
                    watch.reset(time.time())
                    continue
                try:
                    chunk = raw.get(timeout=0.25)
                except queue.Empty:
                    check_input(watch.idle(time.time()))
                    self._auto_send_tick(seg.in_speech)
                    continue
                check_input(watch.feed(chunk, time.time()))
                if len(chunk) != CHUNK_BYTES:
                    continue
                was_speaking = seg.in_speech
                utt = seg.feed(chunk, vad(chunk))
                self._speaking = seg.in_speech
                if seg.in_speech and not was_speaking:
                    speech_start = time.time()
                    self._activity("hearing")
                    live_id = self._live_begin(seg.audio, speech_start)
                elif was_speaking and live_id is not None and self.live:
                    self.live.feed(chunk)
                if was_speaking and not seg.in_speech and not utt:
                    self._activity("idle")  # too short to be speech
                    if self.live:
                        self.live.drop()
                    self._live_done(live_id)
                    live_id = None
                if utt:
                    spoke_end = time.time() - a.end_silence_ms / 1000  # before waiting for the lock
                    if self.live:
                        self.live.end()
                    with self._lock:
                        self._pending += 1
                    # The segmenter reports an utterance only after end_silence of quiet.
                    self._activity("transcribing")
                    self._utterances.put((utt, speech_start, spoke_end, live_id))
                    live_id = None
                if raw.empty():
                    self._auto_send_tick(seg.in_speech)
        except KeyboardInterrupt:
            pass
        finally:
            stream.stop()
            stream.close()
            if self.live:
                self.live.close()
            self._utterances.put(None)
            # Only remove our own entry: another daemon may have written its pid since.
            if PID_FILE.is_file() and PID_FILE.read_text().strip() == str(os.getpid()):
                PID_FILE.unlink(missing_ok=True)
            log("stopped")
        return 0

    def _start_hotkey(self) -> None:
        hk = self.cfg.ui.mute_hotkey
        if not hk:
            return
        try:
            from pynput import keyboard

            keyboard.GlobalHotKeys({hk: self.toggle_mute}).start()
            log(f"mute hotkey: {hk}")
        except Exception as e:
            log(f"✗ hotkey unavailable ({e}); use `mic toggle`")


def send_toggle() -> bool:
    try:
        pid = int(PID_FILE.read_text())
        os.kill(pid, signal.SIGUSR1)
        return True
    except (FileNotFoundError, ValueError, ProcessLookupError):
        return False


__all__ = ["Daemon", "send_toggle", "np"]
