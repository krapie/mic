"""faster-whisper (CTranslate2): runs on a plain CPU, so it works on a Linux server without a GPU (or on an
NVIDIA GPU with `stt.faster_device`).

Whisper always encodes a 30 second window, so the time per utterance depends on the model size and
the CPU, not on how long you spoke. Pick the model with `stt.faster_model`, and measure it with
`mic transcribe your.wav`.
"""

from __future__ import annotations

import numpy as np

from . import BaseTranscriber


class FasterTranscriber(BaseTranscriber):
    def __init__(self, cfg):
        super().__init__(cfg)
        self._model = None

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                self.cfg.faster_model, device=self.cfg.faster_device, compute_type=self.cfg.faster_compute,
                cpu_threads=self.cfg.faster_threads,
            )
        return self._model

    def _decode(self, audio: np.ndarray, language: str | None) -> tuple[str, list[dict]]:
        segments, _info = self._load().transcribe(
            audio,
            language=language,
            initial_prompt=self.prompt(),
            condition_on_previous_text=False,
            temperature=0.0,
            beam_size=1,  # greedy: several times faster than beam search, about as good for short phrases
            vad_filter=False,  # the segmenter already cut the audio
            word_timestamps=self.cfg.mark_unsure_below > 0,
        )
        out = []
        for seg in segments:  # a generator: decoding happens here
            out.append({
                "text": seg.text,
                "no_speech_prob": seg.no_speech_prob,
                "avg_logprob": seg.avg_logprob,
                "compression_ratio": seg.compression_ratio,
                "words": [{"word": w.word, "probability": w.probability} for w in (seg.words or [])],
            })
        return " ".join(o["text"] for o in out), out
