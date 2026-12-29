"""Utterance segmentation from per-chunk speech probabilities. Pure logic, no audio I/O."""

from __future__ import annotations

from collections import deque

CHUNK_SAMPLES = 512  # Silero VAD v5 window at 16 kHz
SAMPLE_RATE = 16000
CHUNK_MS = CHUNK_SAMPLES * 1000 / SAMPLE_RATE  # 32 ms
CHUNK_BYTES = CHUNK_SAMPLES * 2


class Segmenter:
    """Feed 32 ms chunks with their speech probability; get back finished utterances."""

    def __init__(
        self,
        threshold: float = 0.5,
        release: float = 0.35,
        end_silence_ms: int = 700,
        min_speech_ms: int = 300,
        preroll_ms: int = 300,
        max_utterance_s: float = 30.0,
    ):
        self.threshold = threshold
        self.release = release
        self.end_chunks = max(1, round(end_silence_ms / CHUNK_MS))
        self.min_speech_chunks = max(1, round(min_speech_ms / CHUNK_MS))
        self.max_chunks = round(max_utterance_s * 1000 / CHUNK_MS)
        self._preroll: deque[bytes] = deque(maxlen=max(1, round(preroll_ms / CHUNK_MS)))
        self._reset()

    def _reset(self) -> None:
        self._buf: list[bytes] = []
        self._in_speech = False
        self._silence = 0
        self._speech_chunks = 0

    @property
    def in_speech(self) -> bool:
        return self._in_speech

    @property
    def audio(self) -> bytes:
        """The utterance so far, including the moment before speech was detected."""
        return b"".join(self._buf)

    def feed(self, chunk: bytes, prob: float) -> bytes | None:
        if not self._in_speech:
            if prob >= self.threshold:
                self._in_speech = True
                self._buf = list(self._preroll) + [chunk]
                self._preroll.clear()
                self._speech_chunks = 1
                self._silence = 0
            else:
                self._preroll.append(chunk)
            return None

        self._buf.append(chunk)
        if prob >= self.release:  # hysteresis: stay in speech on weaker evidence
            self._silence = 0
            if prob >= self.threshold:
                self._speech_chunks += 1
        else:
            self._silence += 1

        if self._silence >= self.end_chunks or len(self._buf) >= self.max_chunks:
            return self._finish()
        return None

    def flush(self) -> bytes | None:
        return self._finish() if self._in_speech else None

    def _finish(self) -> bytes | None:
        audio = b"".join(self._buf)
        ok = self._speech_chunks >= self.min_speech_chunks
        self._reset()
        return audio if ok else None
