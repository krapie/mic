import json
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import numpy as np
import pytest

from mic.config import Config
from mic.serve import MAX_BODY, PROTOCOL, Service, make_handler


class FakeStt:
    def __init__(self):
        self.said = []
        self.vocab = []
        self.seen_vocab = []

    def transcribe(self, audio, force=False):
        self.seen_vocab.append(list(self.vocab))
        return self.said.pop(0)

    def warm_up(self):
        pass


def pcm(seconds=1.0, level=0.2):
    t = np.arange(int(16000 * seconds)) / 16000
    return (np.sin(2 * np.pi * 220 * t) * level * 32767).astype("<i2").tobytes()


def service(tmp_path, token="", **cfg_kw):
    cfg = Config()
    cfg.keywords.wake_required = True
    cfg.keywords.auto_send_adaptive = False
    for k, v in cfg_kw.items():
        setattr(cfg.keywords, k, v)
    stt = FakeStt()
    return Service(cfg, transcriber=stt, token=token, state_dir=tmp_path), stt


def open_session(svc, sid="web", **body):
    return svc.open_session({"session": sid, **body})


def test_session_then_wake_and_text(tmp_path):
    svc, stt = service(tmp_path)
    reply = open_session(svc)
    assert reply["protocol"] == PROTOCOL and reply["wake"] == ["hey claude"]
    stt.said = ["Hey Claude, fix the login bug"]
    out = svc.utterance("web", pcm(), 1000, 700)
    assert [(a["kind"], a["text"]) for a in out["actions"]] == [("wake", ""), ("type", "fix the login bug")]
    assert out["text"] == "Hey Claude, fix the login bug"
    assert 0 < out["send_in_s"] <= 3.0


def test_speech_without_wake_phrase_is_ignored(tmp_path):
    svc, stt = service(tmp_path)
    open_session(svc)
    stt.said = ["just talking to myself"]
    assert svc.utterance("web", pcm(), 1000, 700)["actions"] == []


def test_quiet_audio_is_not_transcribed(tmp_path):
    svc, stt = service(tmp_path)
    open_session(svc)
    out = svc.utterance("web", pcm(level=0.0001), 1000, 700)
    assert out["ignored"] == "quiet" and stt.seen_vocab == []


def test_tick_sends_after_the_wait_and_conversation_continues(tmp_path):
    svc, stt = service(tmp_path, auto_send_s=0.05, auto_send_min_visible_s=0.0, auto_send_cue_s=0)
    open_session(svc)
    stt.said = ["Hey Claude, run the tests", "and the linter"]
    svc.utterance("web", pcm(), 1000, 0)
    time.sleep(0.12)
    tick = svc.tick("web")
    assert [(a["kind"], a["text"]) for a in tick["actions"]] == [("submit", "auto")]
    assert svc.tick("web")["actions"] == []
    out = svc.utterance("web", pcm(), 1000, 0)  # still in conversation: no wake phrase needed
    assert [a["kind"] for a in out["actions"]] == ["type"]


def test_capabilities_decide_which_phrases_are_commands(tmp_path):
    svc, stt = service(tmp_path)
    open_session(svc, capabilities=["approval", "new_session"])
    stt.said = ["Hey Claude, next session", "approve", "new session"]
    kinds = [[a["kind"] for a in svc.utterance("web", pcm(), 500, 0)["actions"]] for _ in range(3)]
    assert kinds == [["wake", "type"], ["approval"], ["command"]]


def test_vocab_reaches_the_prompt_and_replacements_apply(tmp_path):
    svc, stt = service(tmp_path)
    svc.cfg.stt.replacements = {"clod code": "Claude Code"}
    open_session(svc, vocab=["billing", "invoice"])
    stt.said = ["Hey Claude, open clod code"]
    out = svc.utterance("web", pcm(), 500, 0)
    assert stt.seen_vocab == [["billing", "invoice"]]
    assert out["actions"][-1]["text"] == "open Claude Code"


def test_control_send_cancel_and_forcestop(tmp_path):
    svc, stt = service(tmp_path)
    open_session(svc)
    assert svc.control("web", "send")["actions"] == []  # nothing waiting
    stt.said = ["Hey Claude, draft this"]
    svc.utterance("web", pcm(), 500, 0)
    assert [a["kind"] for a in svc.control("web", "cancel")["actions"]] == ["clear"]
    stt.said = ["Hey Claude, draft that"]
    svc.utterance("web", pcm(), 500, 0)
    assert [a["kind"] for a in svc.control("web", "send")["actions"]] == ["submit"]
    with pytest.raises(Exception, match="unknown command"):
        svc.control("web", "explode")


def test_force_stop_drops_utterances_spoken_before_it(tmp_path):
    svc, stt = service(tmp_path)
    open_session(svc)
    svc.control("web", "forcestop")
    stt.said = ["Hey Claude, too late"]
    out = svc.utterance("web", pcm(), 500, 60000)  # it ended a minute ago, before the stop
    assert out["actions"] == []


def test_unknown_session_and_bad_input(tmp_path):
    svc, _ = service(tmp_path)
    status, body = svc.handle("POST", "/v1/tick", {}, json.dumps({"session": "nope"}).encode())
    assert status == 404
    open_session(svc)
    status, _ = svc.handle("POST", "/v1/utterance", {"X-Mic-Session": "web"}, b"x")
    assert status == 400
    assert svc.handle("GET", "/v1/nothing", {}, b"")[0] == 404


def test_token_is_required_except_for_health(tmp_path):
    svc, _ = service(tmp_path, token="s3cret")
    assert svc.handle("GET", "/v1/health", {}, b"")[0] == 200
    assert svc.handle("GET", "/v1/info", {}, b"")[0] == 401
    assert svc.handle("GET", "/v1/info", {"Authorization": "Bearer wrong"}, b"")[0] == 401
    status, info = svc.handle("GET", "/v1/info", {"Authorization": "Bearer s3cret"}, b"")
    assert status == 200 and info["backend"] in ("mlx", "faster-whisper")


def test_sessions_are_independent_and_session_ids_are_cleaned(tmp_path):
    svc, stt = service(tmp_path)
    assert open_session(svc, "../../etc")["session"] == "....etc"  # no path characters
    a = open_session(svc, "a")["session"]
    b = open_session(svc, "b")["session"]
    stt.said = ["Hey Claude, only in a"]
    svc.utterance(a, pcm(), 500, 0)
    assert svc._get(a).session.dictation.buffer_nonempty
    assert not svc._get(b).session.dictation.buffer_nonempty


def test_over_http(tmp_path):
    svc, stt = service(tmp_path, token="tok")
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(svc))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def call(path, data=None, headers=None, method=None):
        req = urllib.request.Request(base + path, data=data, headers=headers or {}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    try:
        auth = {"Authorization": "Bearer tok"}
        assert call("/v1/health")[0] == 200
        assert call("/v1/session", b'{"session":"web"}', {"Content-Type": "application/json"})[0] == 401
        status, _ = call("/v1/session", b'{"session":"web"}', auth)
        assert status == 200
        stt.said = ["Hey Claude, hello over http"]
        status, out = call("/v1/utterance", pcm(),
                           {**auth, "X-Mic-Session": "web", "X-Mic-Duration-Ms": "1000", "X-Mic-Ended-Ago-Ms": "700"})
        assert status == 200 and out["actions"][-1] == {"kind": "type", "text": "hello over http"}
        status, _ = call("/v1/utterance", b"\x00" * 10, {**auth, "Content-Length": str(MAX_BODY + 1)})
        assert status in (400, 413, 404)
    finally:
        server.shutdown()
        server.server_close()


def test_auto_send_wait_runs_from_the_end_of_speech_not_from_the_end_of_transcribing(tmp_path):
    svc, stt = service(tmp_path, auto_send_s=3.0, auto_send_min_visible_s=0.0, auto_send_cue_s=0)
    open_session(svc)
    slow = stt.transcribe

    def slow_transcribe(audio, force=False):
        time.sleep(0.5)  # a transcription that takes half a second
        return slow(audio, force)

    stt.transcribe = slow_transcribe
    stt.said = ["Hey Claude, run the tests"]
    out = svc.utterance("web", pcm(), 1000, 1000)  # the speech ended a second before it arrived
    # 3 s wait from the end of speech: 1 s already passed in silence, 0.5 s went into transcribing.
    assert out["send_in_s"] == pytest.approx(1.5, abs=0.15)
