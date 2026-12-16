from voice_claude.config import KeywordConfig
from voice_claude.keywords import Dictation


def run(d, *lines, start=1.0):
    out = []
    for i, line in enumerate(lines):
        out.append([(a.kind, a.text) if a.text else (a.kind,) for a in d.feed(line, now=start + i)])
    return out


def test_ignored_without_wake():
    d = Dictation(KeywordConfig())
    assert run(d, "그냥 혼잣말이에요", "fix the bug and send") == [[], []]


def test_wake_type_then_send():
    d = Dictation(KeywordConfig())
    out = run(d, "Hey Claude, 로그인 버그 고쳐줘", "테스트도 추가해줘. Send.")
    assert out[0] == [("wake",), ("type", "로그인 버그 고쳐줘")]
    assert out[1] == [("type", " 테스트도 추가해줘."), ("submit",)]


def test_wake_and_send_in_one_utterance():
    d = Dictation(KeywordConfig())
    out = run(d, "Hey Claude, fix the failing test. Send it")
    assert out == [[("wake",), ("type", "fix the failing test."), ("submit",)]]


def test_wake_variants_and_punctuation():
    for heard in ("Hey, Claude. run the tests", "hey claude run the tests", "Hey Cloud, run the tests"):
        d = Dictation(KeywordConfig())
        assert run(d, heard)[0] == [("wake",), ("type", "run the tests")], heard


def test_korean_speech_after_english_wake():
    d = Dictation(KeywordConfig())
    assert run(d, "Hey Claude, 이 함수 이름을 바꿔줘 send") == [
        [("wake",), ("type", "이 함수 이름을 바꿔줘"), ("submit",)]
    ]


def test_bare_claude_does_not_wake():
    d = Dictation(KeywordConfig())
    assert run(d, "Claude fix the bug", "클로드 버그 고쳐줘") == [[], []]


def test_returns_to_idle_after_send():
    d = Dictation(KeywordConfig())
    run(d, "Hey Claude, hello send")
    assert run(d, "아무 말이나") == [[]]


def test_send_with_empty_buffer_does_nothing():
    d = Dictation(KeywordConfig())
    assert run(d, "Hey Claude, send") == [[("wake",)]]


def test_cancel_only_when_whole_utterance():
    d = Dictation(KeywordConfig())
    out = run(d, "Hey Claude, cancel the old job and rerun it", "cancel")
    assert out[0] == [("wake",), ("type", "cancel the old job and rerun it")]
    assert out[1] == [("clear",)]
    # buffer is empty again, so a following send does not press Enter
    assert run(d, "send") == [[]]


def test_mute_only_when_whole_utterance():
    d = Dictation(KeywordConfig())
    out = run(d, "Hey Claude, mute", "Hey Claude, mute notifications in the app")
    assert out[0] == [("wake",), ("mute",)]
    assert out[1][-1] == ("type", "mute notifications in the app")


def test_send_word_mid_sentence_is_not_a_send():
    d = Dictation(KeywordConfig())
    out = run(d, "Hey Claude, send the email to the team")
    assert ("submit",) not in out[0]
    assert out[0][-1] == ("type", "send the email to the team")


def test_own_utterance_mode():
    d = Dictation(KeywordConfig(send_mode="own_utterance"))
    out = run(d, "Hey Claude, please resend", "send")
    assert ("submit",) not in out[0]
    assert out[1] == [("submit",)]


def test_active_timeout_returns_to_idle():
    d = Dictation(KeywordConfig(active_timeout_s=10))
    d.feed("Hey Claude, 안녕", now=1.0)
    assert d.feed("계속 말해요", now=5.0)[0].kind == "type"
    assert d.feed("너무 늦은 말", now=100.0) == []


def test_always_on_mode_types_everything():
    d = Dictation(KeywordConfig(wake_required=False))
    out = run(d, "버그 고쳐줘", "send")
    assert out[0] == [("type", "버그 고쳐줘")]
    assert out[1] == [("submit",)]
    # stays active after submit
    assert run(d, "다음 작업") == [[("type", "다음 작업")]]


def test_punctuation_only_utterance_ignored():
    d = Dictation(KeywordConfig(wake_required=False))
    assert d.feed("...", now=1.0) == []


def test_auto_send_after_pause():
    d = Dictation(KeywordConfig(auto_send_s=3.0))
    d.feed("Hey Claude, fix the bug", now=10.0)
    assert d.tick(12.0) == []  # still inside the window
    acts = d.tick(13.1)
    assert [(a.kind, a.text) for a in acts] == [("submit", "auto")]
    assert d.tick(20.0) == []  # nothing left to send
    assert d.feed("random talk", now=21.0) == []  # back to idle


def test_continued_speech_postpones_auto_send():
    d = Dictation(KeywordConfig(auto_send_s=3.0))
    d.feed("Hey Claude, fix the bug", now=10.0)
    d.feed("and add a test", now=12.5)
    assert d.tick(14.0) == []
    assert d.tick(15.6)[0].kind == "submit"


def test_cancel_discards_and_prevents_auto_send():
    d = Dictation(KeywordConfig(auto_send_s=3.0))
    d.feed("Hey Claude, delete everything", now=10.0)
    assert [a.kind for a in d.feed("discard that", now=11.5)] == ["clear"]
    assert d.tick(30.0) == []


def test_auto_send_disabled():
    d = Dictation(KeywordConfig(auto_send_s=0))
    d.feed("Hey Claude, fix the bug", now=10.0)
    assert d.tick(100.0) == []


def test_never_mind_variants_clear():
    for phrase in ("never mind", "nevermind", "discard", "delete that"):
        d = Dictation(KeywordConfig())
        d.feed("Hey Claude, something", now=1.0)
        assert [a.kind for a in d.feed(phrase, now=2.0)] == ["clear"], phrase
