from functools import partial

import pytest

from mic.config import Config, KeywordConfig, require_wake
from mic.core.keywords import Dictation

WakeConfig = partial(KeywordConfig, wake_required=True)


def run(d, *lines, start=1.0):
    out = []
    for i, line in enumerate(lines):
        out.append([(a.kind, a.text) if a.text else (a.kind,) for a in d.feed(line, now=start + i)])
    return out


def test_ignored_without_wake():
    d = Dictation(WakeConfig())
    assert run(d, "그냥 혼잣말이에요", "fix the bug and send") == [[], []]


def test_wake_type_then_send():
    d = Dictation(WakeConfig())
    out = run(d, "Hey Claude, 로그인 버그 고쳐줘", "테스트도 추가해줘. Send.")
    assert out[0] == [("wake",), ("type", "로그인 버그 고쳐줘")]
    assert out[1] == [("type", " 테스트도 추가해줘."), ("submit",)]


def test_wake_and_send_in_one_utterance():
    d = Dictation(WakeConfig())
    out = run(d, "Hey Claude, fix the failing test. Send it")
    assert out == [[("wake",), ("type", "fix the failing test."), ("submit",)]]


def test_wake_variants_and_punctuation():
    for heard in ("Hey, Claude. run the tests", "hey claude run the tests", "Hey Cloud, run the tests"):
        d = Dictation(WakeConfig())
        assert run(d, heard)[0] == [("wake",), ("type", "run the tests")], heard


def test_korean_speech_after_english_wake():
    d = Dictation(WakeConfig())
    assert run(d, "Hey Claude, 이 함수 이름을 바꿔줘 send") == [
        [("wake",), ("type", "이 함수 이름을 바꿔줘"), ("submit",)]
    ]


def test_bare_claude_does_not_wake():
    d = Dictation(WakeConfig())
    assert run(d, "Claude fix the bug", "클로드 버그 고쳐줘") == [[], []]


def test_returns_to_idle_after_send():
    d = Dictation(WakeConfig(conversation_s=0))
    run(d, "Hey Claude, hello send")
    assert run(d, "아무 말이나") == [[]]


def test_send_with_empty_buffer_does_nothing():
    d = Dictation(WakeConfig())
    assert run(d, "Hey Claude, send") == [[("wake",)]]


def test_cancel_only_when_whole_utterance():
    d = Dictation(WakeConfig())
    out = run(d, "Hey Claude, cancel the old job and rerun it", "cancel")
    assert out[0] == [("wake",), ("type", "cancel the old job and rerun it")]
    assert out[1] == [("clear",)]
    # buffer is empty again, so a following send does not press Enter
    assert run(d, "send") == [[]]


def test_mute_only_when_whole_utterance():
    d = Dictation(WakeConfig())
    out = run(d, "Hey Claude, mute", "Hey Claude, mute notifications in the app")
    assert out[0] == [("wake",), ("mute",)]
    assert out[1][-1] == ("type", "mute notifications in the app")


def test_send_word_mid_sentence_is_not_a_send():
    d = Dictation(WakeConfig())
    out = run(d, "Hey Claude, send the email to the team")
    assert ("submit",) not in out[0]
    assert out[0][-1] == ("type", "send the email to the team")


def test_own_utterance_mode():
    d = Dictation(WakeConfig(send_mode="own_utterance"))
    out = run(d, "Hey Claude, please resend", "send")
    assert ("submit",) not in out[0]
    assert out[1] == [("submit",)]


def test_active_timeout_returns_to_idle():
    d = Dictation(WakeConfig(active_timeout_s=10))
    d.feed("Hey Claude, 안녕", now=1.0)
    assert d.feed("계속 말해요", now=5.0)[0].kind == "type"
    assert d.feed("너무 늦은 말", now=100.0) == []


def test_timeout_counts_from_when_the_speech_began():
    d = Dictation(WakeConfig(active_timeout_s=20))
    d.commands_enabled = True
    d.feed("Hey Claude, 새 세션", now=4.0)
    # 17 s of speech that began 2 s later and was transcribed 21 s after the command
    assert [a.kind for a in d.feed("긴 문장", now=25.1, spoke_at=23.0, started_at=6.0)] == ["type"]
    # began after the time was over
    d.after_submit(26.0)
    assert d.feed("너무 늦은 말", now=60.0, spoke_at=59.0, started_at=57.0) == []


def test_always_on_mode_types_everything():
    d = Dictation(WakeConfig(wake_required=False))
    out = run(d, "버그 고쳐줘", "send")
    assert out[0] == [("type", "버그 고쳐줘")]
    assert out[1] == [("submit",)]
    # stays active after submit
    assert run(d, "다음 작업") == [[("type", "다음 작업")]]


def test_punctuation_only_utterance_ignored():
    d = Dictation(WakeConfig(wake_required=False))
    assert d.feed("...", now=1.0) == []


def test_auto_send_after_pause():
    d = Dictation(WakeConfig(auto_send_s=3.0, conversation_s=0))
    d.feed("Hey Claude, fix the bug", now=10.0)
    assert d.tick(12.0) == []  # still inside the window
    acts = d.tick(13.1)
    assert [(a.kind, a.text) for a in acts] == [("submit", "auto")]
    assert d.tick(20.0) == []  # nothing left to send
    assert d.feed("random talk", now=21.0) == []  # back to idle


def test_continued_speech_postpones_auto_send():
    d = Dictation(WakeConfig(auto_send_s=3.0))
    d.feed("Hey Claude, fix the bug", now=10.0)
    d.feed("and add a test", now=12.5)
    assert d.tick(14.0) == []
    assert d.tick(15.6)[0].kind == "submit"


def test_cancel_discards_and_prevents_auto_send():
    d = Dictation(WakeConfig(auto_send_s=3.0))
    d.feed("Hey Claude, delete everything", now=10.0)
    assert [a.kind for a in d.feed("discard that", now=11.5)] == ["clear"]
    assert d.tick(30.0) == []


def test_auto_send_disabled():
    d = Dictation(WakeConfig(auto_send_s=0))
    d.feed("Hey Claude, fix the bug", now=10.0)
    assert d.tick(100.0) == []


def test_never_mind_variants_clear():
    for phrase in ("never mind", "nevermind", "discard", "delete that"):
        d = Dictation(WakeConfig())
        d.feed("Hey Claude, something", now=1.0)
        assert [a.kind for a in d.feed(phrase, now=2.0)] == ["clear"], phrase


def test_soft_mute_only_hears_wake_plus_unmute():
    d = Dictation(WakeConfig(mute_mode="soft"))
    out = run(d, "Hey Claude, mic off")
    assert out == [[("wake",), ("mute", "soft")]]
    assert run(d, "Hey Claude, fix the bug send", "random talk", "mic on") == [[], [], []]
    assert run(d, "Hey Claude, mic on") == [[("unmute",)]]
    assert run(d, "Hey Claude, hello") == [[("wake",), ("type", "hello")]]


def test_hard_mute_default_has_no_soft_state():
    d = Dictation(WakeConfig())
    assert run(d, "Hey Claude, mic off") == [[("wake",), ("mute",)]]
    assert d.soft_muted is False


def test_mic_off_aliases_mute():
    for phrase in ("mic off", "stop listening", "mute"):
        d = Dictation(WakeConfig())
        assert [a.kind for a in d.feed("Hey Claude, " + phrase, now=1.0)][-1] == "mute", phrase


def test_editor_commands_need_a_controller():
    d = Dictation(WakeConfig())
    assert run(d, "Hey Claude, next session")[0][-1] == ("type", "next session")


def test_editor_commands_whole_utterance_only_and_drop_pending():
    d = Dictation(WakeConfig())
    d.commands_enabled = True
    out = run(d, "Hey Claude, add a next session button", "previous session")
    assert out[0][-1] == ("type", "add a next session button")
    assert out[1] == [("command", "previous_session")]
    assert d.tick(100.0) == []  # the unsent text is not submitted into the other session
    for said, name in (("new session", "new_session"), ("next window", "next_window"), ("Next session.", "next_session")):
        d.reset()
        assert run(d, "Hey Claude, " + said)[0][-1] == ("command", name)


def test_editor_commands_allow_please():
    d = Dictation(WakeConfig())
    d.commands_enabled = True
    for said in ("previous session please", "Please, previous session."):
        d.reset()
        assert run(d, "Hey Claude, " + said)[0][-1] == ("command", "previous_session")


def test_korean_editor_commands():
    d = Dictation(WakeConfig())
    d.commands_enabled = True
    for said, name in (
        ("이전 세션", "previous_session"), ("이전세션으로 가줘.", "previous_session"),
        ("다음 세션으로 이동해 줘", "next_session"), ("새 세션 열어줘", "new_session"),
        ("다음 창", "next_window"), ("창 전환해 줘", "next_window"),
    ):
        d.reset()
        assert run(d, "Hey Claude, " + said)[0][-1] == ("command", name), said
    d.reset()
    assert run(d, "Hey Claude, 이전 세션 내용 요약해 줘")[0][-1][0] == "type"


def test_stop_interrupts_and_drops_pending_send():
    for said in ("stop", "Stop it.", "interrupt", "멈춰", "멈춰 줘", "그만해"):
        d = Dictation(WakeConfig())
        out = run(d, "Hey Claude, add a button", said)
        assert out[1] == [("interrupt",)], said
        assert d.tick(100.0) == []
    d = Dictation(WakeConfig())
    assert run(d, "Hey Claude, stop the server after the tests")[0][-1][0] == "type"
    d.reset()
    assert run(d, "stop") == [[]]  # without the wake phrase it is just talk


def test_korean_mute_phrases():
    for said in ("음소거", "음소거 해줘", "마이크 꺼 줘", "마이크꺼"):
        assert run(Dictation(WakeConfig()), "Hey Claude, " + said)[0][-1][0] == "mute", said
    d = Dictation(WakeConfig(mute_mode="soft"))
    assert run(d, "Hey Claude, 마이크 꺼", "Hey Claude, 마이크 켜줘")[1] == [("unmute",)]


def test_auto_send_wait_runs_from_the_end_of_speech():
    d = Dictation(WakeConfig(auto_send_s=3.0, auto_send_min_visible_s=0.8))
    # Spoken until t=100, transcription done at t=102.8: the wait (t=103.0) has nearly passed, but the
    # text must stay visible until t=103.6.
    d.feed("Hey Claude, hello", now=102.8, spoke_at=100.0)
    assert d.send_in(102.8) == pytest.approx(0.8)
    assert d.tick(103.5) == []
    assert [a.kind for a in d.tick(103.6)] == ["submit"]


def test_a_longer_wait_than_the_visible_time_is_measured_from_speech_end():
    d = Dictation(WakeConfig(auto_send_s=5.0, auto_send_min_visible_s=0.8))
    d.feed("Hey Claude, hello", now=102.8, spoke_at=100.0)
    assert d.send_in(102.8) == pytest.approx(2.2)  # not 5.0 after the text appeared
    assert d.tick(104.9) == []
    assert [a.kind for a in d.tick(105.0)] == ["submit"]


def test_text_stays_visible_even_when_transcription_is_slow():
    d = Dictation(WakeConfig(auto_send_s=3.0, auto_send_min_visible_s=0.8))
    d.feed("Hey Claude, hello", now=108.0, spoke_at=100.0)  # 8 s to transcribe
    assert d.send_in(108.0) == pytest.approx(0.8)
    assert d.tick(108.7) == []
    assert [a.kind for a in d.tick(108.8)] == ["submit"]


def test_korean_send_phrase_only_counts_alone():
    d = Dictation(WakeConfig())
    out = run(d, "Hey Claude, 메일 초안 작성해줘", "보내줘")
    assert out[1] == [("submit",)]
    d = Dictation(WakeConfig())
    assert run(d, "Hey Claude, 이 메일 보내줘")[0][-1] == ("type", "이 메일 보내줘")
    d = Dictation(WakeConfig())
    assert run(d, "Hey Claude, 보내줘") == [[("wake",)]]  # nothing waiting, so nothing is sent


# -- faster thinking-to-Claude features --------------------------------------------------------
def editor(**kw):
    d = Dictation(WakeConfig(**kw))
    d.commands_enabled = True
    return d


def test_request_ending_is_sent_sooner():
    d = Dictation(WakeConfig(auto_send_s=3.0))
    d.feed("Hey Claude, 테스트 돌려줘", now=10.0, spoke_at=9.0)
    assert d.tick(10.7) == []  # the text stays visible for 0.8s first
    assert [a.kind for a in d.tick(10.9)] == ["submit"]


def test_plain_sentence_keeps_the_long_wait():
    d = Dictation(WakeConfig(auto_send_s=3.0))
    d.feed("Hey Claude, the build is red", now=10.0, spoke_at=9.0)
    assert d.tick(11.0) == []
    assert [a.kind for a in d.tick(12.1)] == ["submit"]


def test_please_cue_and_cue_off():
    d = Dictation(WakeConfig(auto_send_s=3.0))
    d.feed("Hey Claude, run the tests please", now=10.0, spoke_at=9.0)
    assert d.send_in(10.0) == pytest.approx(0.8)
    d = Dictation(WakeConfig(auto_send_s=3.0, auto_send_cue_s=0))
    d.feed("Hey Claude, run the tests please", now=10.0, spoke_at=9.0)
    assert d.send_in(10.0) == pytest.approx(2.0)


def test_conversation_continues_without_wake_phrase():
    d = Dictation(WakeConfig(conversation_s=30))
    d.feed("Hey Claude, fix the bug", now=10.0)
    d.tick(14.0)  # auto send
    assert [a.kind for a in d.feed("and now the tests", now=20.0)] == ["type"]
    assert d.feed("ignored", now=100.0) == []  # conversation window over


def test_wake_phrase_still_works_after_conversation_ends():
    d = Dictation(WakeConfig(conversation_s=30))
    d.feed("Hey Claude, hi send", now=10.0)
    assert d.feed("hello", now=100.0) == []
    assert [a.kind for a in d.feed("Hey Claude, hello", now=101.0)] == ["wake", "type"]


def test_undo_removes_last_sentence_only():
    d = Dictation(WakeConfig())
    d.feed("Hey Claude, first part", now=1.0)
    d.feed("second part", now=2.0)
    acts = d.feed("undo that", now=3.0)
    assert [(a.kind, a.text) for a in acts] == [("undo", "first part")]
    assert d.buffer_nonempty
    acts = d.feed("방금 거 지워줘", now=4.0)
    assert [(a.kind, a.text) for a in acts] == [("undo", "")]
    assert not d.buffer_nonempty
    assert d.feed("undo", now=5.0) == []  # nothing left


def test_redirect_interrupts_then_types():
    d = editor()
    acts = d.feed("Hey Claude, no wait, use the other file", now=1.0)
    assert [(a.kind, a.text) for a in acts] == [("wake", ""), ("interrupt", ""), ("type", "use the other file")]
    acts = d.feed("아니 잠깐 그 파일 말고", now=2.0)
    assert [a.kind for a in acts] == ["interrupt", "type"]


def test_redirect_alone_is_just_text():
    d = editor()
    acts = d.feed("Hey Claude, no wait", now=1.0)
    assert [(a.kind, a.text) for a in acts] == [("wake", ""), ("type", "no wait")]


def test_approval_phrases_only_in_editor_mode_and_whole_utterance():
    d = editor()
    assert [(a.kind, a.text) for a in d.feed("Hey Claude, approve", now=1.0)] == [("wake", ""), ("approval", "approve")]
    assert [(a.kind, a.text) for a in d.feed("항상 허용", now=2.0)] == [("approval", "always")]
    assert [(a.kind, a.text) for a in d.feed("deny", now=3.0)] == [("approval", "deny")]
    assert d.feed("allow the build to run first", now=4.0)[0].kind == "type"
    plain = Dictation(WakeConfig())
    assert [a.kind for a in plain.feed("Hey Claude, approve", now=1.0)] == ["wake", "type"]


@pytest.mark.parametrize("said,n", [
    ("session 2", 2), ("Second session", 2), ("두 번째 세션", 2), ("세션 3", 3), ("3번 세션으로 가 줘", 3),
    ("go to session three", 3),
])
def test_go_to_numbered_session(said, n):
    d = editor()
    acts = d.feed("Hey Claude, " + said, now=1.0)
    assert [(a.kind, a.text) for a in acts][-1] == ("command", f"goto_session:{n}")


def test_session_then_text_needs_a_comma():
    d = editor()
    acts = d.feed("Hey Claude, session 2, run the tests", now=1.0)
    assert [(a.kind, a.text) for a in acts] == [("wake", ""), ("command", "goto_session:2"), ("type", "run the tests")]
    acts = d.feed("session 2 was slow today", now=2.0)
    assert [a.kind for a in acts] == ["type"]


def test_next_mode_command():
    d = editor()
    assert [(a.kind, a.text) for a in d.feed("Hey Claude, next mode", now=1.0)][-1] == ("command", "next_mode")


def test_slash_command_and_file_mention():
    d = editor()
    acts = d.feed("Hey Claude, slash compact", now=1.0, spoke_at=1.0)
    assert [(a.kind, a.text) for a in acts][-1] == ("type", "/compact")
    assert d.send_in(1.0) == pytest.approx(1.0)  # a slash command goes out quickly
    d = editor()
    acts = d.feed("Hey Claude, look at file daemon dot py please", now=1.0)
    assert [(a.kind, a.text) for a in acts][-1] == ("type", "look @daemon.py please")
    d = editor()
    acts = d.feed("Hey Claude, fix a bug", now=1.0)  # "at" alone is not a mention
    assert acts[-1].text == "fix a bug"


def test_phrases_the_client_cannot_do_are_typed_as_text():
    d = editor()
    d.supported = {"approval", "new_session"}  # a browser: no tabs, no Esc key
    assert [a.kind for a in d.feed("Hey Claude, next session", now=1.0)] == ["wake", "type"]
    assert [a.kind for a in d.feed("stop", now=2.0)] == ["type"]
    assert [a.kind for a in d.feed("session 2", now=3.0)] == ["type"]
    assert d.feed("new session", now=4.0)[-1].kind == "command"
    assert d.feed("approve", now=5.0)[-1].kind == "approval"
    assert d.feed("no wait use the other one", now=6.0)[-1].kind == "type"


@pytest.mark.parametrize("said, typed", [
    ("이 함수 고쳐줘", "이 함수 고쳐줘"), ("Hey Claude, 이 함수 고쳐줘", "이 함수 고쳐줘"),
    ("Claude, 이 함수 고쳐줘", "이 함수 고쳐줘"), ("클로드야 이 함수 고쳐줘", "이 함수 고쳐줘"),
    ("Claude Code 설정 열어줘", "Claude Code 설정 열어줘"),
])
def test_no_wake_phrase_by_default(said, typed):
    d = Dictation(KeywordConfig(wake=["hey claude", "claude", "클로드"]))
    assert [a.text for a in d.feed(said, now=1.0) if a.kind == "type"] == [typed]
    d.tick(100.0)
    assert [a.kind for a in d.feed("한참 뒤의 말", now=9999.0)] == ["type"]


def test_require_wake():
    cfg = Config()
    require_wake(cfg, " ")
    assert not cfg.keywords.wake_required
    require_wake(cfg, "Hey Claude")
    assert cfg.keywords.wake_required and "hey cloud" in cfg.keywords.wake  # keeps its other spellings
    require_wake(cfg, "Jarvis, 자비스")
    assert cfg.keywords.wake == ["jarvis", "자비스"]


def test_wake_phrase_from_the_extension(monkeypatch):
    import mic.daemon as dm
    from mic import cli

    seen = []
    monkeypatch.setattr(dm, "Daemon", lambda cfg, **k: seen.append(cfg.keywords) or type("D", (), {"run": lambda s: 0})())
    monkeypatch.setattr(cli, "load_config", lambda path: Config())
    monkeypatch.setenv("MIC_WAKE", "Claude")
    cli.main(["run"])
    monkeypatch.delenv("MIC_WAKE")
    cli.main(["run"])
    assert [k.wake_required for k in seen] == [True, False] and seen[0].wake == ["claude"]
