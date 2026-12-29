"""Speech to text: interchangeable Whisper backends, plus filters for its known hallucinations."""

from __future__ import annotations

import platform
import sys

import numpy as np

from ..config import SttConfig

# Whisper tends to invent these on near-silence or noise. Compared after normalisation.
_HALLUCINATIONS = {
    "thank you", "thanks for watching", "thank you for watching", "you", "bye",
    "시청해주셔서감사합니다", "시청해 주셔서 감사합니다", "구독과좋아요", "구독과 좋아요 부탁드립니다",
    "구독과 좋아요 알림설정 부탁드립니다", "자막제공 배달의민족", "mbc 뉴스",
}


def _squash(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum())


_HALLU_SQUASHED = {_squash(h) for h in _HALLUCINATIONS}


def pcm16_to_float32(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


def rms(audio: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(audio)))) if audio.size else 0.0


def segment_ok(seg: dict, cfg: SttConfig) -> bool:
    """Whisper's own confidence signals: drop non-speech and degenerate segments."""
    if seg.get("no_speech_prob", 0.0) > cfg.no_speech_threshold and seg.get("avg_logprob", 0.0) < cfg.min_avg_logprob:
        return False
    if seg.get("compression_ratio", 0.0) > cfg.max_compression_ratio:
        return False
    return True


def unsure_words(segments: list[dict], below: float) -> list[tuple[str, float]]:
    """(word, probability) for words Whisper itself doubted. It can also be wrong and confident."""
    out = []
    for seg in segments:
        for w in seg.get("words") or []:
            word = w.get("word", "").strip(" .,!?")
            if word and w.get("probability", 1.0) < below:
                out.append((word, float(w["probability"])))
    return out


def is_hallucination(text: str) -> bool:
    return _squash(text) in _HALLU_SQUASHED


class BaseTranscriber:
    """A Whisper backend. Subclasses implement `_decode`; the filtering and prompt handling is shared."""

    def __init__(self, cfg: SttConfig):
        self.cfg = cfg
        self.unsure: list[tuple[str, float]] = []  # doubtful words of the last transcription
        self.skipped = ""  # why the last transcription came back empty, for the log
        self.vocab: list[str] = []  # words from the focused workspace, added to the prompt

    def prompt(self) -> str | None:
        extra = ", ".join(self.vocab)
        text = f"{self.cfg.initial_prompt}, {extra}" if self.cfg.initial_prompt and extra else self.cfg.initial_prompt or extra
        return text[:600] or None  # Whisper only reads the last ~220 tokens of a prompt

    def warm_up(self) -> None:
        self.transcribe(np.zeros(16000, dtype=np.float32), force=True)

    def _decode(self, audio: np.ndarray, language: str | None) -> tuple[str, list[dict]]:
        """(full text, segments as dicts with text, no_speech_prob, avg_logprob, compression_ratio, words)."""
        raise NotImplementedError

    def transcribe(self, audio: np.ndarray, force: bool = False) -> str:
        self.unsure = []
        self.skipped = ""
        if not force and rms(audio) < 1e-4:
            self.skipped = "silence"
            return ""
        lang = None if self.cfg.language in ("", "auto") else self.cfg.language
        text, segments = self._decode(audio, lang)
        heard = bool(text.strip())
        if segments:
            segments = [s for s in segments if segment_ok(s, self.cfg)]
            text = " ".join(s.get("text", "") for s in segments)
        text = " ".join(text.split()).strip()
        if not text:
            self.skipped = "Whisper was not confident it was speech" if heard else "no words recognised"
            return ""
        if is_hallucination(text):
            self.skipped = "a phrase Whisper invents on noise"
            return ""
        self.unsure = unsure_words(segments, self.cfg.mark_unsure_below)
        return text


def resolve_backend(cfg: SttConfig) -> str:
    if cfg.backend != "auto":
        return cfg.backend
    return "mlx" if sys.platform == "darwin" and platform.machine() == "arm64" else "faster-whisper"


def make_transcriber(cfg: SttConfig) -> BaseTranscriber:
    """The Whisper backend named by `stt.backend` ("auto": MLX on an Apple Silicon Mac, else faster-whisper)."""
    backend = resolve_backend(cfg)
    if backend == "mlx":
        from .mlx import MlxTranscriber

        return MlxTranscriber(cfg)
    if backend == "faster-whisper":
        from .faster import FasterTranscriber

        return FasterTranscriber(cfg)
    raise ValueError(f'unknown stt.backend {cfg.backend!r} (use "auto", "mlx" or "faster-whisper")')
