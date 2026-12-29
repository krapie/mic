"""Configuration: defaults in code, overridden by a TOML file."""

from __future__ import annotations

import dataclasses
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_PATHS = [
    Path("config.toml"),
    Path.home() / ".config" / "mic" / "config.toml",
]


@dataclass
class AudioConfig:
    device: str = ""  # "" = system default; otherwise index or name substring
    vad_threshold: float = 0.5  # speech start probability
    vad_release: float = 0.35  # probability below which a chunk counts as silence
    end_silence_ms: int = 700  # silence that closes an utterance
    min_speech_ms: int = 300  # shorter blips are discarded
    preroll_ms: int = 300  # audio kept from before speech was detected
    max_utterance_s: float = 30.0
    min_rms: float = 0.004  # utterances quieter than this are never transcribed
    # Turn our microphone off while Claude itself listens (a voice call, its dictation button), and on again after.
    pause_for_claude: bool = True


@dataclass
class SttConfig:
    # "auto": MLX on an Apple Silicon Mac, faster-whisper everywhere else.
    backend: str = "auto"
    model: str = "mlx-community/whisper-large-v3-turbo"  # backend "mlx"
    # backend "faster-whisper" (CPU): tiny, base, small, medium, large-v3-turbo. Bigger is slower, and a
    # small server CPU needs small or base. compute_type int8 is the fast one; threads 0 = all cores.
    faster_model: str = "small"
    faster_compute: str = "int8"
    faster_threads: int = 0
    # "cpu", or "cuda" for an NVIDIA GPU (needs CUDA 12 and cuDNN 9, as in Dockerfile.cuda; then set
    # faster_compute = "float16"). "auto" picks cuda whenever CTranslate2 sees a driver.
    faster_device: str = "cpu"
    # "auto" detects per utterance (good for mixed ko/en), or "ko" / "en".
    language: str = "auto"
    # Biases decoding toward your vocabulary. Keep it short.
    initial_prompt: str = "Hey Claude, send, Claude Code, VS Code, git, repo, README, docs 폴더, CI, pytest, TypeScript, 커밋, 푸시, 릴리스, 세션, 리팩터링"
    no_speech_threshold: float = 0.6
    min_avg_logprob: float = -1.0
    max_compression_ratio: float = 2.4
    # Log words Whisper was less sure of than this (0 to 1), for example 0.5. 0 = off: it adds about
    # 0.65 s to every transcription.
    mark_unsure_below: float = 0.0
    # Fixed fixes for words Whisper keeps getting wrong: {"wrong": "right"}, whole words, any case.
    replacements: dict[str, str] = field(default_factory=dict)
    # Add file and folder names of the focused VS Code workspace to the prompt, so they are heard right.
    workspace_vocab: bool = True
    workspace_vocab_limit: int = 30


@dataclass
class KeywordConfig:
    # IDLE only reacts to utterances that start with a wake phrase when wake_required.
    wake_required: bool = True
    wake: list[str] = field(
        default_factory=lambda: ["hey claude", "hey cloud", "hey clod", "hay claude", "hey claud"]
    )
    # Said at the END of an utterance: strips the keyword and presses Enter.
    send: list[str] = field(default_factory=lambda: ["send", "send it"])
    # Send phrases that only count as the whole utterance, so "메일 보내줘" is typed as text.
    send_alone: list[str] = field(default_factory=lambda: ["보내줘", "전송해줘"])
    # Only when it is the whole utterance: clears the input line.
    cancel: list[str] = field(
        default_factory=lambda: [
            "cancel", "cancel that", "scratch that", "discard", "discard that",
            "never mind", "nevermind", "delete that",
        ]
    )
    # Only when it is the whole utterance: stops listening until toggled back on.
    mute: list[str] = field(default_factory=lambda: ["mute", "mute mic", "mic off", "stop listening", "음소거", "마이크 꺼"])
    # Interrupt Claude Code (presses Esc). Whole utterance.
    stop: list[str] = field(default_factory=lambda: ["stop", "stop it", "interrupt", "멈춰", "중지", "그만"])
    # Only heard in "soft" mute mode, and only after the wake phrase.
    unmute: list[str] = field(default_factory=lambda: ["mic on", "unmute", "unmute mic", "start listening", "wake up", "마이크 켜"])
    # Editor commands (VS Code extension only). Whole utterance, never typed as text.
    next_session: list[str] = field(default_factory=lambda: ["next session", "다음 세션"])
    previous_session: list[str] = field(default_factory=lambda: ["previous session", "last session", "이전 세션"])
    new_session: list[str] = field(default_factory=lambda: ["new session", "새 세션", "새로운 세션"])
    next_window: list[str] = field(default_factory=lambda: ["next window", "switch window", "다음 창", "창 전환"])
    # "hard": the microphone stream is stopped (true mute); turn it back on from the editor,
    # the status bar or `mic toggle`. "soft": the mic stays open but everything is ignored and
    # not logged except "Hey Claude, mic on".
    mute_mode: str = "hard"
    # "trailing": keyword may end a sentence. "own_utterance": keyword must be said alone
    # (after a pause), which is safer against accidental sends.
    send_mode: str = "trailing"
    # Press Enter this many seconds after the last utterance ended (0 = off, only "send" submits).
    # Say "cancel" / "discard" inside this window to throw the pending text away instead.
    auto_send_s: float = 3.0  # silence after you stop speaking before the text is sent
    # The text must have been on screen this long before it is sent, so Esc or a click can still stop it.
    auto_send_min_visible_s: float = 0.8
    # Learn auto_send_s from your own pauses; the value above is only the starting point.
    auto_send_adaptive: bool = True
    # Seconds of inactivity before ACTIVE falls back to IDLE (wake_required only).
    active_timeout_s: float = 20.0
    # After a send you can keep talking without "Hey Claude" for this long (0 = wake phrase every time).
    conversation_s: float = 30.0
    # A sentence that ends like a request ("... 해줘", "... please") is sent after this shorter wait.
    auto_send_cue_s: float = 1.0
    cue_endings: list[str] = field(
        default_factory=lambda: ["줘", "주세요", "부탁해", "부탁합니다", "please", "thanks"]
    )
    # Whole utterance: removes the last sentence you said and keeps the ones before it.
    undo_last: list[str] = field(
        default_factory=lambda: [
            "undo", "undo that", "undo last", "delete last sentence", "방금 거 지워", "방금 말한 거 지워",
            "마지막 문장 지워",
        ]
    )
    # Start of an utterance followed by more words: presses Esc, then types the rest.
    redirect: list[str] = field(default_factory=lambda: ["no wait", "actually stop", "아니 잠깐", "잠깐만"])
    # Whole utterance, only when Claude Code is asking for permission (see `mic hooks`).
    approve: list[str] = field(default_factory=lambda: ["approve", "allow", "allow it", "허용", "승인"])
    approve_always: list[str] = field(default_factory=lambda: ["always allow", "allow always", "항상 허용", "계속 허용"])
    deny: list[str] = field(default_factory=lambda: ["deny", "reject", "거부", "거절"])
    next_mode: list[str] = field(default_factory=lambda: ["next mode", "cycle mode", "다음 모드", "모드 전환"])


@dataclass
class OutputConfig:
    # "auto": tmux if tmux_target is set, otherwise paste into the focused app.
    mode: str = "auto"
    tmux_target: str = ""  # e.g. "claude:0.0"
    # Paste mode refuses to type unless the frontmost app is one of these (substring, case-insensitive).
    allowed_apps: list[str] = field(
        default_factory=lambda: [
            "code", "cursor", "terminal", "iterm", "ghostty", "wezterm",
            "alacritty", "kitty", "warp", "claude",
        ]
    )
    focus_app: str = ""  # optionally bring this app forward before pasting
    # Key combos pressed before each paste/submit/clear, e.g. a VS Code shortcut bound to
    # "claude-vscode.focus" so the Claude input has the cursor. Must be idempotent (not a toggle).
    focus_keys: list[str] = field(default_factory=list)
    clear_keys: list[str] = field(default_factory=lambda: ["ctrl+u"])
    restore_clipboard: bool = True
    submit_delay_s: float = 0.05
    # Events mode only: pause after asking the controller to focus the Claude input.
    pre_inject_s: float = 0.3
    # Keys for the Claude Code permission prompt: yes, yes and don't ask again, no.
    approve_key: str = "1"
    approve_always_key: str = "2"
    deny_key: str = "esc"
    # Only press them while the Notification hook says a permission prompt is open.
    approval_needs_hook: bool = True


@dataclass
class LiveConfig:
    # Show the words while you speak (macOS 26 or later, run `mic live-setup` once). When the sentence is
    # over, Whisper's text replaces them.
    enabled: bool = False
    # The language you speak most. The macOS engine handles one: English words inside Korean come out in
    # Hangul until Whisper corrects them.
    locale: str = "ko_KR"
    # Recognisers running side by side, their windows shifted against each other. One brings new words about
    # every second, four about every quarter of a second, for more work while you speak.
    lanes: int = 4
    # How that engine spells the wake phrase, in addition to keywords.wake.
    wake: list[str] = field(default_factory=lambda: ["헤이 클로드", "헤이 클라우드", "케이 클로드", "hey 클로드"])


@dataclass
class UiConfig:
    # pynput hotkey syntax, e.g. "<ctrl>+<alt>+m". Empty disables the global hotkey.
    mute_hotkey: str = ""
    log_transcripts: bool = True


@dataclass
class Config:
    audio: AudioConfig = field(default_factory=AudioConfig)
    stt: SttConfig = field(default_factory=SttConfig)
    keywords: KeywordConfig = field(default_factory=KeywordConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    live: LiveConfig = field(default_factory=LiveConfig)
    ui: UiConfig = field(default_factory=UiConfig)


def _apply(section_obj, values: dict, section: str) -> None:
    known = {f.name for f in dataclasses.fields(section_obj)}
    for key, val in values.items():
        if key not in known:
            print(f"[config] unknown key ignored: [{section}] {key}", file=sys.stderr)
            continue
        setattr(section_obj, key, val)


def load_config(path: str | Path | None = None) -> Config:
    cfg = Config()
    candidates = [Path(path)] if path else CONFIG_PATHS
    for p in candidates:
        if p.is_file():
            with p.open("rb") as fh:
                data = tomllib.load(fh)
            for section, values in data.items():
                if hasattr(cfg, section) and isinstance(values, dict):
                    _apply(getattr(cfg, section), values, section)
                else:
                    print(f"[config] unknown section ignored: [{section}]", file=sys.stderr)
            cfg._source = p  # type: ignore[attr-defined]
            break
    return cfg
