"""Speech to text with MLX Whisper, plus filters for Whisper's known hallucinations."""

from __future__ import annotations

import numpy as np

from .config import SttConfig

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


def is_hallucination(text: str) -> bool:
    return _squash(text) in _HALLU_SQUASHED


class Transcriber:
    def __init__(self, cfg: SttConfig):
        self.cfg = cfg

    def warm_up(self) -> None:
        self.transcribe(np.zeros(16000, dtype=np.float32), force=True)

    def transcribe(self, audio: np.ndarray, force: bool = False) -> str:
        import mlx_whisper

        if not force and rms(audio) < 1e-4:
            return ""
        lang = None if self.cfg.language in ("", "auto") else self.cfg.language
        result = mlx_whisper.transcribe(
            audio,
            path_or_hf_repo=self.cfg.model,
            language=lang,
            initial_prompt=self.cfg.initial_prompt or None,
            condition_on_previous_text=False,
            temperature=0.0,
            fp16=True,
            verbose=None,
        )
        segments = result.get("segments") or []
        if segments:
            text = " ".join(s.get("text", "") for s in segments if segment_ok(s, self.cfg))
        else:
            text = result.get("text", "")
        text = " ".join(text.split()).strip()
        return "" if is_hallucination(text) else text
