import json

from mic.core.pauses import MIN_SAMPLES, MIN_WAIT_S, Tuner


def feed(t, gap, n):
    for _ in range(n):
        t.observe(gap)


def test_waits_for_enough_samples_then_converges_down_to_floor():
    t = Tuner(3.0, 0.7)
    feed(t, 1.0, MIN_SAMPLES - 1)
    assert t.wait_s == 3.0 and not t.converged
    feed(t, 1.0, 40)
    assert t.converged and MIN_WAIT_S <= t.wait_s < 2.0


def test_cut_offs_reopen_and_raise_the_wait():
    t = Tuner(3.0, 0.7)
    feed(t, 1.0, 40)
    low = t.wait_s
    feed(t, 6.0, 20)
    assert t.wait_s > low + 1.0
    feed(t, 6.0, 40)
    assert t.converged and abs(t.wait_s - t.target()) <= 0.5


def test_implausible_gaps_are_ignored():
    t = Tuner(3.0, 0.7)
    assert not t.observe(0.05) and not t.observe(60.0)
    assert t.gaps == []


def test_state_persists_until_config_changes(tmp_path):
    p = tmp_path / "tuning.json"
    t = Tuner(3.0, 0.7, p)
    feed(t, 1.0, 20)
    assert Tuner(3.0, 0.7, p).wait_s == t.wait_s
    changed = Tuner(5.0, 0.7, p)
    assert changed.wait_s == 5.0 and changed.gaps == t.gaps


def test_target_is_the_pause_itself_not_reduced_by_transcription_time():
    t = Tuner(3.0, 0.7)
    feed(t, 2.0, 30)
    assert 2.2 <= t.target() <= 2.4  # p95 of the pauses plus a small margin


def test_state_from_an_older_meaning_of_the_wait_is_ignored(tmp_path):
    p = tmp_path / "tuning.json"
    p.write_text(json.dumps({"configured_s": 3.0, "wait_s": 5.6, "stt_s": 2.2, "converged": False,
                             "history": [], "gaps": [7.84, 3.93, 8.22]}))
    t = Tuner(3.0, 0.7, p)
    assert t.wait_s == 3.0 and t.gaps == []
