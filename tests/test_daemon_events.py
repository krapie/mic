import json
import time

from mic.config import Config
from mic.core.keywords import Action
from mic.daemon import EVENT_PREFIX, Daemon


def make(monkeypatch, capsys=None):
    cfg = Config()
    cfg.output.pre_inject_s = 0
    return Daemon(cfg, dry_run=True, events=True)


def events(out: str):
    return [json.loads(line[len(EVENT_PREFIX):]) for line in out.splitlines() if line.startswith(EVENT_PREFIX)]


def test_typed_and_submitted_events(capsys):
    d = make(None)
    d._apply([Action("type", "fix the bug"), Action("submit", "auto")])
    evs = events(capsys.readouterr().out)
    assert evs[0]["event"] == "typed" and evs[0]["text"] == "fix the bug" and evs[0]["pending_s"] == 3.0
    assert evs[1] == {"event": "submitted", "auto": True}


def test_mute_commands_emit_state(capsys):
    d = make(None)
    d.handle_control("mute")
    d.handle_control("mute")  # already muted: no second event
    d.handle_control("unmute")
    states = [e for e in events(capsys.readouterr().out) if e["event"] == "state"]
    assert [e["muted"] for e in states] == [True, False]


def test_cancel_and_send_only_with_pending_text(capsys):
    d = make(None)
    d.handle_control("cancel")
    d.handle_control("send")
    assert [e for e in events(capsys.readouterr().out) if e["event"] in ("cleared", "submitted")] == []
    d.dictation.buffer_nonempty = True
    d.handle_control("cancel")
    assert d.dictation.buffer_nonempty is False
    d.dictation.buffer_nonempty = True
    d.handle_control("send")
    got = [e["event"] for e in events(capsys.readouterr().out) if e["event"] in ("cleared", "submitted")]
    assert got == ["cleared", "submitted"]


def test_unfocused_window_blocks_injection(capsys):
    class Boom:
        def type(self, text):
            raise AssertionError("must not type into an unfocused window")

    d = make(None)
    d.injector = Boom()
    d.handle_control("window 0")
    d._apply([Action("type", "hello")])
    evs = events(capsys.readouterr().out)
    assert not any(e["event"] == "error" for e in evs)  # silent: no error event, no beep
    assert d.dictation.buffer_nonempty is False


def test_unfocused_window_skips_transcription():
    class NoStt:
        def transcribe(self, audio):
            raise AssertionError("must not transcribe while the window is unfocused")

    d = make(None)
    d.transcriber = NoStt()
    d.handle_control("window 0")
    d._process(b"\x01\x00" * 16000)


def test_focused_window_asks_controller_to_focus_input(capsys):
    typed = []

    class Rec:
        def type(self, text):
            typed.append(text)

    d = make(None)
    d.injector = Rec()
    d.handle_control("window 1")
    d._apply([Action("type", "hi")])
    names = [e["event"] for e in events(capsys.readouterr().out)]
    assert names[:2] == ["inject", "typed"] and typed == ["hi"]


def test_second_daemon_exits_when_lock_is_held(tmp_path, monkeypatch, capsys):
    import fcntl

    import mic.daemon as dm

    monkeypatch.setattr(dm, "STATE_DIR", tmp_path)
    monkeypatch.setattr(dm, "PID_FILE", tmp_path / "daemon.pid")
    held = open(tmp_path / "daemon.lock", "w")
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    d = dm.Daemon(Config(), dry_run=True, events=True)
    assert d.run() == dm.ALREADY_RUNNING
    assert any(e["event"] == "already_running" for e in events(capsys.readouterr().out))


def test_command_emits_event_and_next_window_presses_keys(capsys):
    pressed = []

    class Rec:
        def press(self, combo):
            pressed.append(combo)

    d = make(None)
    d.injector = Rec()
    d.handle_control("window 1")
    d._apply([Action("command", "next_session"), Action("command", "next_window")])
    evs = [e for e in events(capsys.readouterr().out) if e["event"] == "command"]
    assert [e["name"] for e in evs] == ["next_session", "next_window"]
    assert pressed == ["cmd+`"]


def test_learns_from_continuations_and_cut_offs_only():
    from mic.core.pauses import Tuner

    d = make(None)
    d.tuner = Tuner(3.0, 0.7)
    said = iter(["Hey Claude, fix the", "bug in the parser", "and add a test", "Hey Claude, thanks"])
    d.transcriber.transcribe = lambda audio: next(said)
    loud = b"\x00\x20" * 16000
    now = time.time() - 6  # so the earlier speech really is in the past
    d._process(loud, now, now + 1)
    d._process(loud, now + 3, now + 4)  # continued after 2s
    assert d.tuner.gaps == [2.0]
    d._apply([Action("submit", "auto")])
    d._process(loud, time.time() + 1, time.time() + 2)  # resumed without a wake phrase: cut off
    assert len(d.tuner.gaps) == 2
    d._apply([Action("submit", "auto")])
    d._process(loud, time.time() + 1, time.time() + 2)  # a new request is not a cut-off
    assert len(d.tuner.gaps) == 2


def test_activity_events_for_the_status_bar(capsys):
    d = make(None)
    said = iter(["just talking to someone", "Hey Claude, hello"])
    d.transcriber.transcribe = lambda audio: next(said)
    loud = b"\x00\x20" * 16000
    assert d._process(loud) is False
    assert d._process(loud) is True
    capsys.readouterr()
    d._speaking = True
    d._activity("idle")  # must not hide speech that is still going on
    d.handle_control("window 0")
    d._activity("hearing")
    assert [e["phase"] for e in events(capsys.readouterr().out) if e["event"] == "activity"] == ["idle"]


def test_unsure_words_are_picked_from_word_probabilities():
    from mic.stt import unsure_words

    segments = [{"words": [{"word": " repo", "probability": 0.95}, {"word": " 덕스,", "probability": 0.31}]}, {}]
    assert unsure_words(segments, 0.5) == [("덕스", 0.31)]
    assert unsure_words(segments, 0) == []


def test_stop_presses_interrupt():
    pressed = []

    class Rec:
        def interrupt(self):
            pressed.append("esc")

    d = make(None)
    d.injector = Rec()
    d._apply([Action("interrupt")])
    assert pressed == ["esc"]


def test_force_stop_mutes_and_drops_what_was_in_flight(capsys):
    d = make(None)
    d.transcriber.transcribe = lambda audio: "Hey Claude, hello"
    d.dictation.buffer_nonempty = True
    now = time.time()
    d.handle_control("forcestop")
    assert d.muted.is_set() and not d.dictation.buffer_nonempty
    assert d._process(b"\x00\x20" * 16000, now - 2, now - 1) is False
    names = [e["event"] for e in events(capsys.readouterr().out)]
    assert "cleared" in names and "typed" not in names


def test_events_mode_clears_a_vscode_input_by_default():
    cfg = Config()
    Daemon(cfg, dry_run=True, events=True)
    assert cfg.output.clear_keys == ["cmd+a", "backspace"]
    custom = Config()
    custom.output.clear_keys = ["ctrl+a", "ctrl+k"]
    Daemon(custom, dry_run=True, events=True)
    assert custom.output.clear_keys == ["ctrl+a", "ctrl+k"]
    tmux = Config()
    tmux.output.tmux_target = "claude:0.0"
    Daemon(tmux, dry_run=True, events=True)
    assert tmux.output.clear_keys == ["ctrl+u"]


def test_latency_lines_are_logged(capsys):
    d = make(None)
    d._spoke_end = time.time() - 2.0
    d._last_stt_s = 1.4
    d._apply([Action("type", "fix the bug"), Action("submit", "auto")])
    err = capsys.readouterr().out
    assert "typed 2.0s after you stopped (stt 1.4s)" in err
    assert "sent 2.0s after you stopped (wait 3.0s)" in err


class FakeInjector:
    def __init__(self):
        self.calls = []

    def type(self, text):
        self.calls.append(("type", text))

    def press(self, combo):
        self.calls.append(("press", combo))

    def clear(self, keys):
        self.calls.append(("clear", tuple(keys)))

    def submit(self):
        self.calls.append(("submit",))

    def interrupt(self):
        self.calls.append(("interrupt",))


def with_injector(monkeypatch, tmp_path):
    from mic import daemon

    monkeypatch.setattr(daemon, "PERMISSION_FILE", tmp_path / "permission-pending")
    d = make(None)
    d.injector = FakeInjector()
    return d, daemon


def test_approval_needs_an_open_permission_prompt(monkeypatch, tmp_path, capsys):
    d, daemon = with_injector(monkeypatch, tmp_path)
    d._apply([Action("approval", "approve")])
    assert d.injector.calls == []  # nothing pending: no stray "1" typed into the chat
    assert "approval ignored" in capsys.readouterr().out
    daemon.PERMISSION_FILE.write_text("1")
    d._apply([Action("approval", "approve")])
    assert d.injector.calls == [("press", "1")]
    assert not daemon.PERMISSION_FILE.exists()
    daemon.PERMISSION_FILE.write_text("1")
    d._apply([Action("approval", "always")])
    assert d.injector.calls[-1] == ("press", "2")


def test_deny_presses_esc_and_announces_it(monkeypatch, tmp_path, capsys):
    d, daemon = with_injector(monkeypatch, tmp_path)
    daemon.PERMISSION_FILE.write_text("1")
    d._apply([Action("approval", "deny")])
    assert d.injector.calls == [("press", "esc")]
    names = [e["event"] for e in events(capsys.readouterr().out)]
    assert names.index("interrupting") < names.index("approval")


def test_stale_permission_marker_is_ignored(monkeypatch, tmp_path):
    import os
    import time

    d, daemon = with_injector(monkeypatch, tmp_path)
    daemon.PERMISSION_FILE.write_text("1")
    old = time.time() - 3600
    os.utime(daemon.PERMISSION_FILE, (old, old))
    assert d.permission_pending() is False


def test_undo_retypes_what_is_left(monkeypatch, tmp_path):
    d, _ = with_injector(monkeypatch, tmp_path)
    d._apply([Action("undo", "first part")])
    assert d.injector.calls == [("clear", ("cmd+a", "backspace")), ("type", "first part")]
    d.injector.calls.clear()
    d._apply([Action("undo", "")])
    assert d.injector.calls == [("clear", ("cmd+a", "backspace"))]


def test_next_mode_and_goto_session(monkeypatch, tmp_path, capsys):
    d, _ = with_injector(monkeypatch, tmp_path)
    monkeypatch.setattr("time.sleep", lambda *_: None)
    d._apply([Action("command", "next_mode"), Action("command", "goto_session:2")])
    assert d.injector.calls == [("press", "shift+tab")]
    cmds = [e["name"] for e in events(capsys.readouterr().out) if e["event"] == "command"]
    assert cmds == ["next_mode", "goto_session:2"]


def test_workspace_command_feeds_the_prompt(tmp_path, monkeypatch):
    d = make(None)
    (tmp_path / "billing").mkdir()
    (tmp_path / "billing" / "invoice.py").write_text("")
    d.handle_control(f"workspace {tmp_path}")
    assert "billing" in d.transcriber.vocab
    assert "billing" in d.transcriber.prompt() and d.cfg.stt.initial_prompt.split(",")[0] in d.transcriber.prompt()
    d.cfg.stt.workspace_vocab = False
    d.transcriber.vocab = []
    d.handle_control(f"workspace {tmp_path}/billing")
    assert d.transcriber.vocab == []


def test_replacements_apply_to_transcripts(monkeypatch):
    d = make(None)
    d.cfg.stt.replacements = {"clod code": "Claude Code"}
    monkeypatch.setattr(d.transcriber, "transcribe", lambda audio: "open clod code")
    import numpy as np

    from mic import daemon

    monkeypatch.setattr(daemon, "rms", lambda a: 1.0)
    monkeypatch.setattr(daemon, "pcm16_to_float32", lambda b: np.ones(1600, dtype=np.float32))
    seen = []
    monkeypatch.setattr(d.dictation, "feed", lambda text, now, spoke_at=None, started_at=None: seen.append(text) or [])
    d._process(b"x", 1.0, 2.0)
    assert seen == ["open Claude Code"]


def test_unfocused_speech_is_reported_as_ignored(capsys):
    d = Daemon(Config(), dry_run=True, events=True)
    d.handle_control("window 0")
    assert d._process(b"\x00\x01" * 1600) is False
    assert {"event": "ignored", "reason": "unfocused"} in events(capsys.readouterr().out)


def test_input_watch_notices_a_dead_or_silent_microphone():
    from mic.daemon import InputWatch

    w = InputWatch(gone_s=4, silent_s=4)
    w.reset(0)
    assert w.feed(b"\x01\x00", 1) is None  # sound: fine, no change
    assert w.feed(b"\x00\x00", 4) is None  # a quiet room is not a fault yet
    assert w.feed(b"\x00\x00", 5.5) == (False, "silent")  # only zeros for 4 s: no permission
    assert w.feed(b"\x00\x00", 6) is None  # reported once
    assert w.feed(b"\x02\x00", 7) == (True, "")
    assert w.idle(10) is None
    assert w.idle(11.5) == (False, "no_audio")  # no chunks at all: the device went away
    w.reset(20)  # unmuted: the stream restarts with a fresh grace period
    assert w.feed(b"\x01\x00", 20.1) == (True, "")


class _Hears:
    def __init__(self, text, skipped=""):
        self.text, self.skipped, self.unsure = text, skipped, []

    def transcribe(self, audio):
        return self.text


LOUD = b"\x00\x20" * 16000


def test_long_continuation_is_typed(capsys):
    d = make(None)
    now = time.time()
    d.transcriber = _Hears("Hey Claude, first part")
    d._process(LOUD, now - 40, now - 38)
    d.dictation._last_activity = now - 25  # that was typed 25 s ago; the next sentence took 24 s
    d.transcriber = _Hears("second part")
    assert d._process(LOUD, now - 24, now - 1)
    typed = [e["text"] for e in events(capsys.readouterr().out) if e["event"] == "typed"]
    assert typed == ["first part", " second part"]


def test_ignored_speech_says_why(capsys):
    d = make(None)
    now = time.time()
    d._process(b"\x01\x00" * 16000, now - 2, now - 1)
    d.transcriber = _Hears("", "a phrase Whisper invents on noise")
    d._process(LOUD, now - 2, now - 1)
    d.transcriber = _Hears("room talk")
    d._process(LOUD, now - 2, now - 1)
    d.handle_control("window 0")
    d._process(LOUD, now - 2, now - 1)
    d._process(LOUD, now - 2, now - 1)
    lines = [x for x in capsys.readouterr().out.splitlines() if "ignored:" in x]
    assert len(lines) == 4
    for line, why in zip(lines, ["too quiet", "invents on noise", "no wake phrase", "not the focused window"], strict=True):
        assert why in line


def test_steps_aside_while_claude_listens(capsys):
    d = make(None)
    d.claude_listens(True)
    assert d.muted.is_set()
    states = [e for e in events(capsys.readouterr().out) if e["event"] == "state"]
    assert states[-1] == {"event": "state", "muted": True, "by": "claude"}
    d.claude_listens(False)
    assert not d.muted.is_set()


def test_your_own_mute_is_kept_after_a_call():
    d = make(None)
    d.toggle_mute()
    d.claude_listens(True)
    d.claude_listens(False)
    assert d.muted.is_set()
    d.toggle_mute()
    d.claude_listens(True)
    d.toggle_mute()  # you turn it on during the call: it stays on
    d.claude_listens(True)
    assert not d.muted.is_set()


def test_which_programs_are_claude():
    from mic.micuse import is_claude

    assert is_claude("/Applications/Visual Studio Code.app/x/Code Helper (Plugin)")
    assert is_claude("/Users/me/.local/bin/claude")
    assert not is_claude("/Applications/Discord.app/Contents/MacOS/Discord Helper")
    assert not is_claude("/System/Library/PrivateFrameworks/CoreSpeech.framework/corespeechd")
