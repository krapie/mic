# mic

[![CI](https://github.com/krapie/mic/actions/workflows/ci.yml/badge.svg)](https://github.com/krapie/mic/actions/workflows/ci.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](./LICENSE)
[![VS Code Marketplace](https://img.shields.io/badge/VS%20Code-mic--voice-007ACC)](https://marketplace.visualstudio.com/items?itemName=krapie.mic-voice)

*[한국어 가이드](./README.ko.md)*

Local voice dictation for Claude Code. Turn the microphone on and speak: it transcribes
speech on your Mac with Whisper, and types it into Claude Code. A spoken keyword presses Enter.
You can dictate in Korean and English in the same session. The keywords are English.

Nothing leaves your machine and no audio is written to disk. (The optional `mic serve`, for web apps, runs where you
choose; see [docs/serve.md](docs/serve.md).) Only the transcribed text is
logged, and you can turn that off with `ui.log_transcripts = false`.

```
mic -> Silero VAD -> utterance -> MLX Whisper -> keyword machine -> tmux / paste -> Claude Code
```

## Quick start

Requires an Apple Silicon Mac, [uv](https://docs.astral.sh/uv/) and `git`.

```bash
code --install-extension krapie.mic-voice
```

Reload VS Code. The extension offers to download mic into `~/mic`; say yes. The first start then
downloads the Whisper model (about 1.5 GB). Allow Microphone and Accessibility access for Visual Studio
Code when macOS asks. To run it from a terminal instead, see [docs/setup.md](docs/setup.md).

## What to say

| You say | What happens |
|---|---|
| Anything | Types it into Claude Code, and sends it after a pause |
| "send" | Sends right away |
| "cancel" | Clears the input |
| "stop" / "멈춰" | Interrupts Claude Code (Esc) |
| "mic off" / "음소거" | Turns the microphone off |
| "next session" / "이전 세션" | Switches Claude Code tabs (VS Code) |
| "new session" / "새 세션" | Opens a new session (VS Code) |
| "next window" / "다음 창" | Switches VS Code windows |

The microphone starts off: click `mic muted` in the status bar to turn it on. While it is on, everything you say is
typed. To leave it on all day, set a wake phrase such as "Claude" in the VS Code setting `mic.wakePhrase`; then only
speech that starts with it counts.

## Documentation

- [Using mic](docs/usage.md): phrases, safety rules, feedback
- [Setup](docs/setup.md): install, output modes, running at login
- [VS Code extension](docs/vscode.md): voice commands, settings, permissions
- [Tuning and troubleshooting](docs/tuning.md): auto-send wait, common problems, known limits
- [Architecture](docs/architecture.md): how the pieces fit
- [Development](docs/development.md): tests, events protocol, releases

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Report security problems as described in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
