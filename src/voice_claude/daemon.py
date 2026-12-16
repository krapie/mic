"""The always-on loop: mic -> VAD -> segmenter -> Whisper -> keyword machine -> injector."""

from __future__ import annotations

import os
import queue
import signal
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

from .config import Config
from .injector import InjectError, make_injector
from .keywords import Dictation
from .segmenter import CHUNK_BYTES, CHUNK_SAMPLES, SAMPLE_RATE, Segmenter
from .stt import Transcriber, pcm16_to_float32, rms

STATE_DIR = Path.home() / ".cache" / "voice-claude"
PID_FILE = STATE_DIR / "daemon.pid"

_SOUNDS = {
    "wake": "Tink",
    "submit": "Pop",
    "clear": "Funk",
    "mute": "Bottle",
    "unmute": "Glass",
    "error": "Basso",
}


def log(msg: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


def resolve_device(spec: str):
    if not spec:
        return None
    return int(spec) if spec.isdigit() else spec


class Daemon:
    def __init__(self, cfg: Config, dry_run: bool = False):
        self.cfg = cfg
        self.dry_run = dry_run
        self.dictation = Dictation(cfg.keywords)
        self.transcriber = Transcriber(cfg.stt)
        self.injector = None if dry_run else make_injector(cfg.output)
        self.muted = threading.Event()
        self._unmuted = threading.Event()
        self._unmuted.set()
        self._utterances: queue.Queue[bytes | None] = queue.Queue()
        self._pending = 0  # utterances queued or being transcribed
        self._lock = threading.Lock()  # guards dictation state, counters and the injector
        self._stop = threading.Event()

    # -- feedback --------------------------------------------------------
    def _sound(self, name: str) -> None:
        if self.cfg.ui.sounds and name in _SOUNDS:
            path = f"/System/Library/Sounds/{_SOUNDS[name]}.aiff"
            subprocess.Popen(["afplay", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def toggle_mute(self, *_args) -> None:
        if self.muted.is_set():
            self.muted.clear()
            self._unmuted.set()
            log("🎙  unmuted")
            self._sound("unmute")
        else:
            self.muted.set()
            self._unmuted.clear()
            log("🔇 muted (microphone stream stopped)")
            self._sound("mute")

    # -- actions ---------------------------------------------------------
    def _apply(self, actions) -> None:
        for a in actions:
            try:
                if a.kind == "wake":
                    self._sound("wake")
                elif a.kind == "mute":
                    if not self.muted.is_set():
                        self.toggle_mute()
                elif a.kind == "type":
                    log(f"⌨  type: {a.text!r}" if self.cfg.ui.log_transcripts else "⌨  type")
                    if self.injector:
                        self.injector.type(a.text)
                elif a.kind == "submit":
                    log("↵  submit (auto, after pause)" if a.text == "auto" else "↵  submit")
                    self._sound("submit")
                    if self.injector:
                        self.injector.submit()
                elif a.kind == "clear":
                    log("⌫  clear input")
                    self._sound("clear")
                    if self.injector:
                        self.injector.clear(self.cfg.output.clear_keys)
            except InjectError as e:
                self.dictation.buffer_nonempty = False  # nothing was delivered
                log(f"✗ {e}")
                self._sound("error")

    # -- STT worker ------------------------------------------------------
    def _worker(self) -> None:
        while True:
            pcm = self._utterances.get()
            if pcm is None:
                return
            try:
                self._process(pcm)
            finally:
                with self._lock:
                    self._pending -= 1

    def _process(self, pcm: bytes) -> None:
        audio = pcm16_to_float32(pcm)
        if rms(audio) < self.cfg.audio.min_rms:
            return
        t0 = time.time()
        try:
            text = self.transcriber.transcribe(audio)
        except Exception as e:  # keep the daemon alive on a bad utterance
            log(f"✗ transcription failed: {e}")
            return
        dt = time.time() - t0
        if not text:
            return
        shown = text if self.cfg.ui.log_transcripts else "(hidden)"
        log(f"👂 [{len(audio) / SAMPLE_RATE:.1f}s audio, {dt:.2f}s stt] {shown}")
        with self._lock:
            # The auto-send pause is measured from when the text appears, so you always get
            # the full window to say "cancel" after seeing it.
            self._apply(self.dictation.feed(text, now=time.time()))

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
        PID_FILE.write_text(str(os.getpid()))
        signal.signal(signal.SIGUSR1, self.toggle_mute)
        signal.signal(signal.SIGTERM, lambda *_: self._stop.set())
        self._start_hotkey()

        log(f"loading model {self.cfg.stt.model} ...")
        self.transcriber.warm_up()
        vad = SileroVoiceActivityDetector()
        a = self.cfg.audio
        seg = Segmenter(a.vad_threshold, a.vad_release, a.end_silence_ms, a.min_speech_ms, a.preroll_ms, a.max_utterance_s)
        threading.Thread(target=self._worker, daemon=True).start()

        raw: queue.Queue[bytes] = queue.Queue()

        def callback(indata, frames, time_info, status):
            raw.put(bytes(indata))

        stream = sd.RawInputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="int16",
            blocksize=CHUNK_SAMPLES, device=resolve_device(a.device), callback=callback,
        )
        mode = "dry-run (no typing)" if self.dry_run else type(self.injector).__name__
        k = self.cfg.keywords
        log(f"ready. output={mode} wake={k.wake[:2]} send={k.send[:2]} auto_send={k.auto_send_s}s (SIGUSR1 / `voice-claude toggle` mutes)")
        if self.injector and type(self.injector).__name__ == "PasteInjector":
            from .injector import accessibility_trusted

            if not accessibility_trusted():
                log("✗ Accessibility permission missing: paste mode cannot press keys. "
                    "Grant it to the app that launched this (System Settings, Privacy & Security, Accessibility).")
        self._sound("unmute")
        stream.start()
        try:
            while not self._stop.is_set():
                if self.muted.is_set():
                    stream.stop()
                    seg.flush()
                    vad.reset()
                    while self.muted.is_set() and not self._stop.is_set():
                        self._unmuted.wait(0.5)
                    stream.start()
                    continue
                try:
                    chunk = raw.get(timeout=0.25)
                except queue.Empty:
                    self._auto_send_tick(seg.in_speech)
                    continue
                if len(chunk) != CHUNK_BYTES:
                    continue
                utt = seg.feed(chunk, vad(chunk))
                if utt:
                    with self._lock:
                        self._pending += 1
                    self._utterances.put(utt)
                if raw.empty():
                    self._auto_send_tick(seg.in_speech)
        except KeyboardInterrupt:
            pass
        finally:
            stream.stop()
            stream.close()
            self._utterances.put(None)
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
            log(f"✗ hotkey unavailable ({e}); use `voice-claude toggle`")


def send_toggle() -> bool:
    try:
        pid = int(PID_FILE.read_text())
        os.kill(pid, signal.SIGUSR1)
        return True
    except (FileNotFoundError, ValueError, ProcessLookupError):
        return False


__all__ = ["Daemon", "send_toggle", "np"]
