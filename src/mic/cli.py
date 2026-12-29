"""mic command line."""

from __future__ import annotations

import argparse
import json
import plistlib
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from .config import load_config
from .core.segmenter import CHUNK_BYTES, SAMPLE_RATE


def _load_audio(path: str) -> np.ndarray:
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(SAMPLE_RATE), "-"],
        capture_output=True, check=True,
    ).stdout
    return np.frombuffer(out, dtype=np.int16).astype(np.float32) / 32768.0


def cmd_run(args, cfg) -> int:
    from .daemon import Daemon

    return Daemon(cfg, dry_run=args.dry_run, events=args.events).run()


def cmd_devices(args, cfg) -> int:
    import sounddevice as sd

    print(sd.query_devices())
    return 0


# Container settings: each variable, when set, replaces one [stt] field of config.toml.
ENV_STT = (
    ("MIC_STT_BACKEND", "backend"),
    ("MIC_FASTER_MODEL", "faster_model"),
    ("MIC_FASTER_COMPUTE", "faster_compute"),
    ("MIC_FASTER_DEVICE", "faster_device"),
    ("MIC_LANGUAGE", "language"),
)


def apply_env(cfg, environ=None) -> None:
    import os

    environ = os.environ if environ is None else environ
    for env, field in ENV_STT:
        if environ.get(env):
            setattr(cfg.stt, field, environ[env])


def cmd_transcribe(args, cfg) -> int:
    from .stt import make_transcriber

    apply_env(cfg)

    t = make_transcriber(cfg.stt)
    t0 = time.time()
    t.warm_up()  # loading the model is a one-time cost; time the decoding without it
    print(f"model loaded in {time.time() - t0:.1f}s")
    for f in args.files:
        audio = _load_audio(f)
        for _ in range(args.repeat):
            t0 = time.time()
            text = t.transcribe(audio)
            print(f"{f}: {text!r}  ({audio.size / SAMPLE_RATE:.1f}s audio, {time.time() - t0:.2f}s)")
    return 0


def cmd_run_file(args, cfg) -> int:
    """Push audio files through VAD, segmenter, STT and the keyword machine (no typing)."""
    from pysilero_vad import SileroVoiceActivityDetector

    from .core.keywords import Dictation
    from .core.segmenter import Segmenter
    from .stt import make_transcriber

    a = cfg.audio
    vad = SileroVoiceActivityDetector()
    seg = Segmenter(a.vad_threshold, a.vad_release, a.end_silence_ms, a.min_speech_ms, a.preroll_ms, a.max_utterance_s)
    stt = make_transcriber(cfg.stt)
    dictation = Dictation(cfg.keywords)
    now = 0.0
    for f in args.files:
        pcm = (_load_audio(f) * 32768).astype(np.int16).tobytes()
        pcm += b"\x00" * (SAMPLE_RATE * 2)  # trailing silence closes the last utterance
        utts = []
        for i in range(0, len(pcm) - CHUNK_BYTES + 1, CHUNK_BYTES):
            chunk = pcm[i : i + CHUNK_BYTES]
            u = seg.feed(chunk, vad(chunk))
            if u:
                utts.append(u)
        print(f"{f}: {len(utts)} utterance(s)")
        for u in utts:
            text = stt.transcribe(np.frombuffer(u, dtype=np.int16).astype(np.float32) / 32768.0)
            now += 1.0
            acts = dictation.feed(text, now=now) if text else []
            print(f"  heard {text!r:55} -> {[(x.kind, x.text) if x.text else x.kind for x in acts]}")
    return 0


def cmd_simulate(args, cfg) -> int:
    """Run text lines through the keyword machine and show the resulting actions."""
    from .core.keywords import Dictation

    d = Dictation(cfg.keywords)
    now = 0.0
    for line in args.lines:
        now += 1.0
        acts = d.feed(line, now=now)
        print(f"{line!r:50} -> {[(a.kind, a.text) if a.text else a.kind for a in acts]}")
    return 0


def cmd_toggle(args, cfg) -> int:
    from .daemon import send_toggle

    if send_toggle():
        print("toggled mute")
        return 0
    print("daemon is not running", file=sys.stderr)
    return 1


def cmd_check(args, cfg) -> int:
    import sounddevice as sd

    print(f"config: {getattr(cfg, '_source', 'defaults')}")
    try:
        dev = sd.query_devices(kind="input")
        print(f"mic: {dev['name']}")
    except Exception as e:
        print(f"mic: ✗ {e}")
    for tool in ("ffmpeg", "tmux"):
        found = subprocess.run(["which", tool], capture_output=True).returncode == 0
        print(f"{tool}: {'ok' if found else 'missing'}")
    if cfg.output.tmux_target:
        r = subprocess.run(["tmux", "has-session", "-t", cfg.output.tmux_target.split(":")[0]], capture_output=True)
        print(f"tmux target {cfg.output.tmux_target}: {'ok' if r.returncode == 0 else '✗ session not found'}")
    from .injector import accessibility_trusted, frontmost_app

    print(f"frontmost app: {frontmost_app()!r}")
    print(f"accessibility (needed for paste mode): {'ok' if accessibility_trusted() else '✗ not granted to this process'}")
    return 0


def cmd_test_inject(args, cfg) -> int:
    from .injector import make_injector

    inj = make_injector(cfg.output)
    print(f"injecting into {type(inj).__name__} in 3 seconds. Focus your Claude Code input now.")
    time.sleep(3)
    inj.type(args.text)
    if args.submit:
        inj.submit()
    return 0


def cmd_calibrate(args, cfg) -> int:
    """Listen to the room and suggest audio.min_rms and vad settings."""
    import sounddevice as sd
    from pysilero_vad import SileroVoiceActivityDetector

    from .daemon import resolve_device

    vad = SileroVoiceActivityDetector()

    def record(seconds: float, label: str):
        print(label, flush=True)
        n = int(seconds * SAMPLE_RATE)
        buf = sd.rec(n, samplerate=SAMPLE_RATE, channels=1, dtype="int16", device=resolve_device(cfg.audio.device))
        sd.wait()
        pcm = buf.tobytes()
        probs = [vad(pcm[i : i + CHUNK_BYTES]) for i in range(0, len(pcm) - CHUNK_BYTES, CHUNK_BYTES)]
        return pcm, probs

    ambient, aprobs = record(3, "Stay quiet for 3 seconds ...")
    a_rms = float(np.sqrt(np.mean((np.frombuffer(ambient, dtype=np.int16) / 32768.0) ** 2)))
    speech, sprobs = record(5, "Now speak normally for 5 seconds ...")
    s_arr = np.frombuffer(speech, dtype=np.int16) / 32768.0
    s_rms = float(np.sqrt(np.mean(s_arr**2)))
    print(f"\nambient rms {a_rms:.4f}   speech rms {s_rms:.4f}")
    print(f"ambient max speech-prob {max(aprobs):.2f} (should stay under vad_threshold {cfg.audio.vad_threshold})")
    print(f"speech  max speech-prob {max(sprobs):.2f}, chunks above threshold: "
          f"{sum(p >= cfg.audio.vad_threshold for p in sprobs)}/{len(sprobs)}")
    print("\nSuggested [audio] settings:")
    print(f"  min_rms = {max(a_rms * 2.5, 0.002):.4f}")
    if max(aprobs) >= cfg.audio.vad_threshold:
        print(f"  vad_threshold = {min(0.9, max(aprobs) + 0.1):.2f}   # room noise triggers the VAD")
    if max(sprobs) < cfg.audio.vad_threshold + 0.1:
        print("  # speech barely clears the VAD: lower vad_threshold or move closer to the mic")
    return 0


def cmd_install_service(args, cfg) -> int:
    project = Path(__file__).resolve().parents[2]
    uv = subprocess.run(["which", "uv"], capture_output=True, text=True).stdout.strip() or "uv"
    plist = {
        "Label": "dev.mic",
        "ProgramArguments": [uv, "run", "--project", str(project), "mic", "run"]
        + (["--config", str(Path(args.config).resolve())] if args.config else []),
        "WorkingDirectory": str(project),
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": str(Path.home() / "Library/Logs/mic.log"),
        "StandardErrorPath": str(Path.home() / "Library/Logs/mic.log"),
        "EnvironmentVariables": {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"},
    }
    dest = Path.home() / "Library/LaunchAgents/dev.mic.plist"
    if args.print_only:
        sys.stdout.buffer.write(plistlib.dumps(plist))
        return 0
    dest.write_bytes(plistlib.dumps(plist))
    print(f"wrote {dest}\nStart it with:\n  launchctl bootstrap gui/$(id -u) {dest}\nStop it with:\n  launchctl bootout gui/$(id -u) {dest}")
    return 0


def cmd_serve(args, cfg) -> int:
    """Serve the dictation brain over HTTP (see docs/serve.md)."""
    import os

    from .serve import run_server

    apply_env(cfg)
    token = os.environ.get("MIC_SERVE_TOKEN", "")
    if args.token_file:
        token = Path(args.token_file).read_text().strip()
    state = Path(os.environ.get("MIC_STATE_DIR") or Path.home() / ".cache" / "mic") / "serve"
    return run_server(cfg, args.host, args.port, token, state, args.log_transcripts)


def cmd_live_setup(args, cfg) -> int:
    """Build the live text helper and install the macOS speech model for `live.locale`."""
    from .daemon import STATE_DIR
    from .live import LiveError, build, install_model

    try:
        print("building the helper ...")
        helper = build(STATE_DIR)
        print(f"installing the macOS speech model for {cfg.live.locale} (downloaded once) ...")
        print(f"ready: {install_model(helper, cfg.live.locale)}")
    except LiveError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    if not cfg.live.enabled:
        print("Turn it on in config.toml:\n  [live]\n  enabled = true")
    return 0


def cmd_hooks(args, cfg) -> int:
    """Add or remove the Claude Code hooks that let mic know about permission prompts."""
    from . import hooks

    path = Path(args.path) if args.path else hooks.SETTINGS
    current = hooks.load(path)
    if args.action == "print":
        print(json.dumps({"hooks": hooks.desired()}, indent=2, ensure_ascii=False))
        return 0
    new = hooks.install(current) if args.action == "install" else hooks.remove(current)
    if new == current:
        print(f"{path}: nothing to change")
        return 0
    backup = hooks.save(path, new)
    print(f"{path}: hooks {'installed' if args.action == 'install' else 'removed'}"
          + (f" (old file kept as {backup})" if backup else ""))
    print("Restart your Claude Code sessions to load them.")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="mic", description=__doc__)
    p.add_argument("--config", help="path to config.toml")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="start the always-on listener")
    r.add_argument("--dry-run", action="store_true", help="transcribe and show actions, but type nothing")
    r.add_argument("--events", action="store_true",
                   help="controller mode: JSON events on stdout (prefix '@@mic '), commands on stdin")
    r.set_defaults(fn=cmd_run)
    sub.add_parser("devices", help="list audio devices").set_defaults(fn=cmd_devices)
    t = sub.add_parser("transcribe", help="transcribe audio files with the configured model")
    t.add_argument("files", nargs="+")
    t.add_argument("--repeat", type=int, default=1, help="decode each file this many times (to see warm timings)")
    t.set_defaults(fn=cmd_transcribe)
    rf = sub.add_parser("run-file", help="run audio files through the full pipeline without typing")
    rf.add_argument("files", nargs="+")
    rf.set_defaults(fn=cmd_run_file)
    s = sub.add_parser("simulate", help="run text lines through the keyword machine")
    s.add_argument("lines", nargs="+")
    s.set_defaults(fn=cmd_simulate)
    sub.add_parser("toggle", help="mute/unmute the running daemon").set_defaults(fn=cmd_toggle)
    sub.add_parser("check", help="check mic, tools and tmux target").set_defaults(fn=cmd_check)
    ti = sub.add_parser("test-inject", help="type text into the configured target after 3 seconds")
    ti.add_argument("text")
    ti.add_argument("--submit", action="store_true")
    ti.set_defaults(fn=cmd_test_inject)
    sub.add_parser("calibrate", help="measure room noise and suggest audio settings").set_defaults(fn=cmd_calibrate)
    sv = sub.add_parser("install-service", help="write a launchd agent plist")
    sv.add_argument("--print-only", action="store_true")
    sv.set_defaults(fn=cmd_install_service)

    sv2 = sub.add_parser("serve", help="serve the dictation brain over HTTP for a web app")
    sv2.add_argument("--host", default="127.0.0.1", help="address to listen on (default: this machine only)")
    sv2.add_argument("--port", type=int, default=8765)
    sv2.add_argument("--token-file", help="file with the bearer token (or set MIC_SERVE_TOKEN)")
    sv2.add_argument("--log-transcripts", action="store_true", help="show what was heard in the log (off by default)")
    sv2.set_defaults(fn=cmd_serve)
    sub.add_parser("live-setup", help="prepare live text while you speak (macOS 26 or later)").set_defaults(
        fn=cmd_live_setup)
    h = sub.add_parser("hooks", help="install the Claude Code hooks behind voice approve and deny")
    h.add_argument("action", choices=["install", "remove", "print"])
    h.add_argument("--path", help="settings file (default ~/.claude/settings.json)")
    h.set_defaults(fn=cmd_hooks)

    args = p.parse_args(argv)
    cfg = load_config(args.config)
    return args.fn(args, cfg)


if __name__ == "__main__":
    raise SystemExit(main())
