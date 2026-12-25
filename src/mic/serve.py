"""`mic serve`: the same dictation brain over HTTP, for a web app or another client.

The client (a browser, see packages/client) captures the microphone, cuts it into utterances and posts
each one here as raw 16 kHz 16-bit mono PCM. The service transcribes it, runs the keyword machine and
answers with the actions to apply (type, submit, clear, undo, interrupt, approval, command). It never
presses a key itself. Audio is held in memory only, for the one request, and never written or logged.
Protocol: docs/protocol.md.
"""

from __future__ import annotations

import copy
import hmac
import json
import re
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import Config
from .core.keywords import Action
from .core.segmenter import SAMPLE_RATE
from .core.session import Session
from .core.textfix import apply_replacements
from .stt import make_transcriber, pcm16_to_float32, rms

PROTOCOL = 1
MAX_BODY = 2_000_000  # about 60 s of audio; the client cuts utterances at 30 s
MAX_SESSIONS = 16
SESSION_TTL_S = 6 * 3600
_SAFE_ID = re.compile(r"[^A-Za-z0-9_.-]")


def log(msg: str, level: str = "INFO") -> None:
    # The level word lets log collectors that keep only leveled lines (INFO, ERROR) keep these.
    print(f"{time.strftime('%H:%M:%S')} {level} {msg}", flush=True)


def action_json(a: Action) -> dict:
    return {"kind": a.kind, "text": a.text}


class Conflict(Exception):
    """A request the service refuses; carries the HTTP status."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class ServeSession:
    def __init__(self, session: Session):
        self.session = session
        self.lock = threading.Lock()
        self.vocab: list[str] = []
        self.used = time.time()


class Service:
    """Everything except sockets, so tests can call it directly."""

    def __init__(self, cfg: Config, transcriber=None, token: str = "", state_dir: Path | None = None,
                 log_transcripts: bool = False):
        self.cfg = cfg
        self.transcriber = transcriber or make_transcriber(cfg.stt)
        self.token = token
        self.state_dir = state_dir
        self.log_transcripts = log_transcripts
        self._stt_lock = threading.Lock()  # one decode at a time: the CPU is the limit
        self._sessions: dict[str, ServeSession] = {}
        self._lock = threading.Lock()

    # -- sessions --------------------------------------------------------
    def _new_session(self, sid: str) -> ServeSession:
        cfg = copy.deepcopy(self.cfg)  # the tuner changes the wait: keep it per session
        state = self.state_dir / f"tuning-{sid}.json" if self.state_dir else None
        if state:
            state.parent.mkdir(parents=True, exist_ok=True)
        session = Session.with_tuning(cfg, state)
        session.dictation.commands_enabled = True
        return ServeSession(session)

    def _get(self, sid: str) -> ServeSession:
        with self._lock:
            now = time.time()
            for k in [k for k, v in self._sessions.items() if now - v.used > SESSION_TTL_S]:
                del self._sessions[k]
            s = self._sessions.get(sid)
            if s is None:
                raise Conflict(HTTPStatus.NOT_FOUND, "unknown session: post /v1/session first")
            s.used = now
            return s

    def open_session(self, body: dict) -> dict:
        sid = _SAFE_ID.sub("", str(body.get("session") or ""))[:64]
        if not sid:
            raise Conflict(HTTPStatus.BAD_REQUEST, "session id is required")
        with self._lock:
            s = self._sessions.get(sid)
            if s is None:
                if len(self._sessions) >= MAX_SESSIONS:
                    raise Conflict(HTTPStatus.TOO_MANY_REQUESTS, "too many sessions")
                s = self._sessions[sid] = self._new_session(sid)
            s.used = time.time()
        caps = body.get("capabilities")
        s.session.dictation.supported = set(map(str, caps)) if isinstance(caps, list) else None
        vocab = body.get("vocab")
        s.vocab = [str(v)[:40] for v in vocab[:60]] if isinstance(vocab, list) else []
        k = s.session.cfg.keywords
        return {"protocol": PROTOCOL, "session": sid, "auto_send_s": k.auto_send_s,
                "wake_required": k.wake_required, "wake": k.wake[:1]}

    # -- requests --------------------------------------------------------
    def _reply(self, s: ServeSession, actions: list[Action], now: float, **extra) -> dict:
        for a in actions:
            if a.kind == "submit":
                s.session.note_submit(a.text == "auto", now)
        left = s.session.dictation.send_in(now)
        return {"actions": [action_json(a) for a in actions],
                "send_in_s": None if left is None else round(left, 2),
                "auto_send_s": s.session.cfg.keywords.auto_send_s, **extra}

    def utterance(self, sid: str, pcm: bytes, duration_ms: float, ended_ago_ms: float) -> dict:
        s = self._get(sid)
        arrived = time.time()  # the speech ended ended_ago_ms before this; transcribing comes after
        if len(pcm) < 2 or len(pcm) % 2:
            raise Conflict(HTTPStatus.BAD_REQUEST, "body must be 16-bit PCM")
        audio = pcm16_to_float32(pcm)
        if rms(audio) < self.cfg.audio.min_rms:
            return self._reply(s, [], time.time(), text="", ignored="quiet")
        t0 = time.time()
        with self._stt_lock:
            self.transcriber.vocab = s.vocab
            text = self.transcriber.transcribe(audio)
        stt_s = time.time() - t0
        text = apply_replacements(text, self.cfg.stt.replacements)
        now = time.time()
        end = arrived - max(0.0, ended_ago_ms) / 1000
        start = end - max(duration_ms, len(audio) / SAMPLE_RATE * 1000) / 1000
        with s.lock:
            s.session.stt_time(stt_s)
            out = s.session.feed(text, start, end, now) if text else None
            actions = out.actions if out else []
            if out and out.pause:
                log(f"⏱  pause {out.pause.gap:.1f}s (wait {out.pause.wait:.1f}s, target {out.pause.target:.1f}s)")
            reply = self._reply(s, actions, now, text=text, stt_s=round(stt_s, 2))
        shown = text if self.log_transcripts else "(hidden)"
        log(f"👂 [{len(audio) / SAMPLE_RATE:.1f}s audio, {stt_s:.2f}s stt, {len(actions)} actions] {shown}")
        return reply

    def tick(self, sid: str) -> dict:
        s = self._get(sid)
        now = time.time()
        with s.lock:
            return self._reply(s, s.session.tick(now), now)

    def control(self, sid: str, command: str) -> dict:
        s = self._get(sid)
        now = time.time()
        d = s.session.dictation
        with s.lock:
            actions: list[Action] = []
            if command == "send" and d.buffer_nonempty:
                d.buffer_nonempty = False
                d.after_submit(now)
                actions = [Action("submit")]
            elif command == "cancel" and d.buffer_nonempty:
                d.buffer_nonempty = False
                actions = [Action("clear")]
            elif command == "forcestop":
                s.session.force_stop(now)
            elif command not in ("send", "cancel", "forcestop"):
                raise Conflict(HTTPStatus.BAD_REQUEST, f"unknown command {command!r}")
            return self._reply(s, actions, now)

    def info(self) -> dict:
        from .stt import resolve_backend

        st = self.cfg.stt
        backend = resolve_backend(st)
        return {"protocol": PROTOCOL, "backend": backend,
                "model": st.model if backend == "mlx" else st.faster_model}

    # -- routing ---------------------------------------------------------
    def authorized(self, header: str) -> bool:
        if not self.token:
            return True
        return hmac.compare_digest(header.encode(), f"Bearer {self.token}".encode())

    def handle(self, method: str, path: str, headers, body: bytes) -> tuple[int, dict]:
        try:
            if method == "GET" and path == "/v1/health":
                return 200, {"ok": True, "protocol": PROTOCOL}
            if not self.authorized(headers.get("Authorization", "")):
                return 401, {"error": "unauthorized"}
            if method == "GET" and path == "/v1/info":
                return 200, self.info()
            if method == "POST" and path == "/v1/utterance":
                return 200, self.utterance(
                    headers.get("X-Mic-Session", ""), body,
                    float(headers.get("X-Mic-Duration-Ms") or 0), float(headers.get("X-Mic-Ended-Ago-Ms") or 0),
                )
            if method == "POST" and path in ("/v1/session", "/v1/tick", "/v1/control"):
                data = json.loads(body or b"{}")
                if not isinstance(data, dict):
                    raise Conflict(HTTPStatus.BAD_REQUEST, "JSON object expected")
                if path == "/v1/session":
                    return 200, self.open_session(data)
                if path == "/v1/tick":
                    return 200, self.tick(str(data.get("session", "")))
                return 200, self.control(str(data.get("session", "")), str(data.get("command", "")))
            return 404, {"error": "not found"}
        except Conflict as e:
            return int(e.status), {"error": str(e)}
        except (ValueError, json.JSONDecodeError):
            return 400, {"error": "bad request"}
        except Exception as e:  # a bad utterance must not kill the service
            log(f"✗ {type(e).__name__}: {e}", "ERROR")
            return 500, {"error": "internal error"}


def make_handler(service: Service):
    class Handler(BaseHTTPRequestHandler):
        timeout = 60
        protocol_version = "HTTP/1.1"
        # Headers and body are two small writes: without this, Nagle and the client's delayed ACK hold the
        # second one back for ~200 ms on every reply of a kept-alive connection.
        disable_nagle_algorithm = True

        def _go(self, method: str) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self.close_connection = True
                return self._send(413, {"error": "too large"})
            body = self.rfile.read(length) if length else b""
            status, data = service.handle(method, self.path.split("?")[0], self.headers, body)
            self._send(status, data)

        def _send(self, status: int, data: dict) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            # One request per connection: a few requests a minute gain nothing from keep-alive, and a reused
            # connection that sat idle made the next reply (the auto-send tick) arrive 100-250 ms late.
            self.send_header("Connection", "close")
            self.close_connection = True
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):  # noqa: N802
            self._go("GET")

        def do_POST(self):  # noqa: N802
            self._go("POST")

        def log_message(self, *_args):  # request lines carry nothing we want in a log
            pass

    return Handler


def is_loopback(host: str) -> bool:
    return host in ("127.0.0.1", "::1", "localhost")


def run_server(cfg: Config, host: str, port: int, token: str, state_dir: Path, log_transcripts: bool = False) -> int:
    if not token and not is_loopback(host):
        log("✗ refusing to listen on a network address without a token: set MIC_SERVE_TOKEN", "ERROR")
        return 2
    service = Service(cfg, token=token, state_dir=state_dir, log_transcripts=log_transcripts)
    log(f"loading the speech model ({service.info()['backend']}: {service.info()['model']}) ...")
    t0 = time.time()
    service.transcriber.warm_up()
    log(f"model ready in {time.time() - t0:.1f}s")
    server = ThreadingHTTPServer((host, port), make_handler(service))
    server.daemon_threads = True
    log(f"mic serve on http://{host}:{port} (protocol {PROTOCOL}, {'token required' if token else 'NO TOKEN'})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
