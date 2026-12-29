import time

import pytest

from mic.config import Config, KeywordConfig
from mic.core.keywords import Dictation
from mic.core.textfix import edit, follow
from mic.daemon import Daemon

WAKE = Config().live.wake


class Screen:
    """An input field: what the injector calls would leave in it."""

    def __init__(self):
        self.text, self.sent = "", []

    def type(self, text):
        self.text += text

    def replace(self, backspaces, text):
        assert backspaces <= len(self.text)
        self.text = self.text[: len(self.text) - backspaces] + text

    def release(self):
        pass

    def clear(self, keys):
        self.text = ""

    def submit(self):
        self.sent.append(self.text)
        self.text = ""

    def interrupt(self):
        pass


class Hears:
    unsure: list = []

    def __init__(self, text):
        self.text = text

    def transcribe(self, audio):
        return self.text


LOUD = b"\x00\x20" * 16000


@pytest.fixture
def d():
    cfg = Config()
    cfg.output.pre_inject_s = 0
    d = Daemon(cfg, dry_run=True, events=True)
    d.injector = Screen()
    return d


def show(d, uid, text):
    d._live_open.setdefault(uid, time.time())
    d._on_live(uid, text)
    d._show_live()
    return d.injector.text


def finish(d, uid, text):
    d.transcriber = Hears(text)
    now = time.time()
    d._process(LOUD, now - 1, now)
    d._live_done(uid)
    return d.injector.text


def test_edit():
    assert edit("커밋하고 푸", "커밋하고 푸쉬") == (0, "쉬")
    assert edit("커밋하고 푸쉬", "커밋하고 push") == (2, "push")
    assert edit("abc", "") == (3, "")


@pytest.mark.parametrize("shown, heard, result", [
    ("", "리에팅", "리에팅"),
    ("리에팅 업데이트", "리 업데이트하고", "리에팅 업데이트하고"),  # an earlier word does not flicker
    ("것 같아 커믹하", "것 같아 커밋하고 푸", "것 같아 커밋하고 푸"),  # the end is corrected
    ("돌린 다음에 풀", "돌린 다음에", "돌린 다음에 풀"),  # a result that lags behind changes nothing
    ("완전히", "다른 말", "다른 말"),
])
def test_follow(shown, heard, result):
    assert follow(shown, heard) == result


def test_your_clipboard_comes_back_once_after_live_text(monkeypatch):
    import mic.injector as inj

    board = ["mine"]
    monkeypatch.setattr(inj, "_pbcopy", lambda t: board.__setitem__(0, t))
    monkeypatch.setattr(inj, "_pbpaste", lambda: board[0])
    monkeypatch.setattr(inj, "press_combo", lambda kb, combo: None)
    p = inj.PasteInjector(Config().output)
    monkeypatch.setattr(p, "_guard", lambda: None)
    monkeypatch.setattr(p, "_kb", lambda: None)
    p.replace(0, "a")
    p.replace(1, "b")
    p.release()
    assert board == ["mine"]
    p.replace(0, "c")
    board[0] = "copied meanwhile"
    p.release()
    assert board == ["copied meanwhile"]


@pytest.mark.parametrize("said, shown", [
    ("헤이", None), ("헤이클로드", ""), ("헤이클로드 리에팅 업데이트", "리에팅 업데이트"), ("케이 클로드야 이거 봐", "이거 봐"),
    ("그냥 하는 말", None), ("Hey Claude, 이 함수 고쳐", "이 함수 고쳐"),
    ("헤이클로드 다음", ""), ("헤이클로드 다음 세션 열어줘", ""), ("헤이클로드 다음에 할 일은", "다음에 할 일은"),
    ("헤이클로드 두 번째", ""), ("헤이클로드 두 번째 버그를 먼저 고쳐줘", "두 번째 버그를 먼저 고쳐줘"),
    ("헤이클로드 잠깐만 그거 말고", ""),
])
def test_live_text_shows_only_what_is_meant_for_us(said, shown):
    dictation = Dictation(KeywordConfig())
    dictation.commands_enabled = True
    assert dictation.live_text(said, 0.0, WAKE) == shown
    assert not dictation.active and not dictation.buffer_nonempty  # looking changes nothing


def test_live_text_without_wake_phrase_only_in_a_conversation():
    dictation = Dictation(KeywordConfig(active_timeout_s=20))
    dictation.feed("Hey Claude, hi", now=100.0)
    assert dictation.live_text("이어서 말하는 중", 110.0, WAKE) == "이어서 말하는 중"
    assert dictation.live_text("헤이", 110.0, WAKE) == ""
    assert dictation.live_text("한참 뒤의 말", 130.0, WAKE) is None
    dictation.soft_muted = True
    assert dictation.live_text("헤이클로드 비밀", 110.0, WAKE) is None


def test_whisper_replaces_live_text_and_only_that_is_sent(d):
    assert show(d, 1, "헤이클로드 커밋하고") == "커밋하고"
    assert show(d, 1, "헤이클로드 커밋하고 푸쉬해줘") == "커밋하고 푸쉬해줘"
    assert finish(d, 1, "Hey Claude, commit 하고 push 해줘") == "commit 하고 push 해줘"
    assert show(d, 2, "그리고 파이 테스트") == "commit 하고 push 해줘 그리고 파이 테스트"
    assert finish(d, 2, "그리고 pytest send") == ""
    assert d.injector.sent == ["commit 하고 push 해줘 그리고 pytest"]


def test_live_text_does_not_come_back_after_whisper(d):
    show(d, 1, "헤이클로드 커밋하고 푸쉬해줘")
    d.transcriber = Hears("Hey Claude, commit 하고 push 해줘")
    d._process(LOUD, time.time() - 1, time.time())
    d._show_live()  # the live thread wakes up before the worker is done with the utterance
    assert d.injector.text == "commit 하고 push 해줘"


def test_next_utterance_waits_for_its_turn(d):
    show(d, 1, "헤이클로드 첫 문장입니다")
    assert show(d, 2, "다음 문장입니다") == "첫 문장입니다"
    assert finish(d, 1, "Hey Claude, 첫 문장") == "첫 문장"
    d._show_live()
    assert d.injector.text == "첫 문장 다음 문장입니다"


@pytest.mark.parametrize("final", ["", "Hey Claude, next session"])
def test_live_text_is_taken_back_when_it_was_not_dictation(d, final):
    show(d, 1, "헤이클로드 넥스트 세션")
    assert finish(d, 1, final) == ""


def test_text_you_typed_yourself_survives(d):
    d.injector.text = "내가 쓴 글 "
    show(d, 1, "헤이클로드 잡음이었던 말")
    assert finish(d, 1, "") == "내가 쓴 글 "


def test_send_button_does_not_send_unfinished_words(d):
    d.dictation.feed("Hey Claude, first", now=time.time())
    d.injector.text = "first"
    show(d, 1, "두 번째 문장을 말하는 중")
    d.handle_control("send")
    assert d.injector.sent == ["first"]


def test_force_stop_leaves_the_text_and_never_presses_backspace(d):
    show(d, 1, "헤이클로드 말하는 중")
    d.force_stop()
    d.injector.text += " 직접 입력"
    d._live_done(1)
    assert d.injector.text == "말하는 중 직접 입력"


def test_no_keys_in_an_unfocused_window(d):
    show(d, 1, "헤이클로드 말하는 중")
    d.handle_control("window 0")
    assert show(d, 1, "헤이클로드 말하는 중입니다") == "말하는 중"
    d._live_done(1)
    assert d.injector.text == "말하는 중" and d._live_typed == ""


def test_missing_helper_only_turns_live_text_off(d, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("mic.daemon.STATE_DIR", tmp_path)
    d.cfg.live.enabled = True
    d._start_live()
    assert d.live is None and "mic live-setup" in capsys.readouterr().out
