from voice_claude.segmenter import CHUNK_BYTES, Segmenter
from voice_claude.stt import is_hallucination, segment_ok
from voice_claude.config import SttConfig

CH = b"\x01\x00" * (CHUNK_BYTES // 2)


def feed_all(seg, probs):
    return [u for p in probs if (u := seg.feed(CH, p)) is not None]


def make():
    return Segmenter(threshold=0.5, release=0.35, end_silence_ms=320, min_speech_ms=160, preroll_ms=64)


def test_one_utterance_emitted_after_silence():
    out = feed_all(make(), [0.0] * 5 + [0.9] * 20 + [0.0] * 20)
    assert len(out) == 1
    assert len(out[0]) >= 20 * CHUNK_BYTES


def test_preroll_is_included():
    out = feed_all(make(), [0.0] * 10 + [0.9] * 10 + [0.0] * 20)
    # 2 preroll chunks + 10 speech + 10 trailing silence chunks
    assert len(out[0]) == (2 + 10 + 10) * CHUNK_BYTES


def test_short_blip_discarded():
    assert feed_all(make(), [0.9, 0.9] + [0.0] * 30) == []


def test_pause_shorter_than_end_silence_keeps_one_utterance():
    out = feed_all(make(), [0.9] * 10 + [0.0] * 5 + [0.9] * 10 + [0.0] * 20)
    assert len(out) == 1


def test_hysteresis_keeps_speech_on_weak_chunks():
    out = feed_all(make(), [0.9] * 10 + [0.4] * 30 + [0.0] * 20)
    assert len(out) == 1
    assert len(out[0]) >= 40 * CHUNK_BYTES


def test_two_utterances():
    out = feed_all(make(), [0.9] * 10 + [0.0] * 20 + [0.9] * 10 + [0.0] * 20)
    assert len(out) == 2


def test_max_length_cuts():
    seg = Segmenter(max_utterance_s=0.5)
    assert len(feed_all(seg, [0.9] * 40)) >= 1


def test_hallucination_filter():
    assert is_hallucination("Thank you.")
    assert is_hallucination("시청해 주셔서 감사합니다.")
    assert not is_hallucination("Thank you for fixing the bug")


def test_segment_confidence_filter():
    cfg = SttConfig()
    assert not segment_ok({"no_speech_prob": 0.9, "avg_logprob": -1.5}, cfg)
    assert segment_ok({"no_speech_prob": 0.9, "avg_logprob": -0.2}, cfg)
    assert not segment_ok({"compression_ratio": 3.0}, cfg)
