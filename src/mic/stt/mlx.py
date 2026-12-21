"""MLX Whisper: fast on Apple Silicon (Metal)."""

from __future__ import annotations

import numpy as np

from . import BaseTranscriber


class MlxTranscriber(BaseTranscriber):
    def _decode(self, audio: np.ndarray, language: str | None) -> tuple[str, list[dict]]:
        import mlx_whisper

        result = mlx_whisper.transcribe(
            audio,
            path_or_hf_repo=self.cfg.model,
            language=language,
            initial_prompt=self.prompt(),
            condition_on_previous_text=False,
            temperature=0.0,
            fp16=True,
            verbose=None,
            word_timestamps=self.cfg.mark_unsure_below > 0,  # needed for per-word probability
        )
        return result.get("text", ""), result.get("segments") or []
