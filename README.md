# mic

[![CI](https://github.com/krapie/mic/actions/workflows/ci.yml/badge.svg)](https://github.com/krapie/mic/actions/workflows/ci.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](./LICENSE)
[![VS Code Marketplace](https://img.shields.io/badge/VS%20Code-mic--voice-007ACC)](https://marketplace.visualstudio.com/items?itemName=krapie.mic-voice)

*[한국어 가이드](./README.ko.md)*

Always-on local voice dictation for Claude Code. It listens to your microphone, transcribes
speech on your Mac with Whisper, and types it into Claude Code. A spoken keyword presses Enter.
You can dictate in Korean and English in the same session. The keywords are English.

Nothing leaves your machine and no audio is written to disk. Only the transcribed text is
logged, and you can turn that off with `ui.log_transcripts = false`.

```
mic -> Silero VAD -> utterance -> MLX Whisper -> keyword machine -> tmux / paste -> Claude Code
```

## Quick start

Requires an Apple Silicon Mac and [uv](https://docs.astral.sh/uv/). The first run downloads the Whisper
model (about 1.5 GB).

```bash
git clone https://github.com/krapie/mic.git ~/Downloads/mic   # the extension looks here by default
cd ~/Downloads/mic
uv sync
cp config.example.toml config.toml
cd vscode && npm run package && code --install-extension mic-voice-*.vsix
```

Reload VS Code, then allow Microphone and Accessibility access for Visual Studio Code. To run it from a
terminal instead, see [docs/setup.md](docs/setup.md).

## What to say

| You say | What happens |
|---|---|
| "Hey Claude, ..." | Types what follows into Claude Code, and sends it after a pause |
| "send" | Sends right away |
| "Hey Claude, cancel" | Clears the input |
| "Hey Claude, stop" / "멈춰" | Interrupts Claude Code (Esc) |
| "Hey Claude, mic off" / "음소거" | Turns the microphone off |
| "Hey Claude, next session" / "이전 세션" | Switches Claude Code tabs (VS Code) |
| "Hey Claude, new session" / "새 세션" | Opens a new session (VS Code) |
| "Hey Claude, next window" / "다음 창" | Switches VS Code windows |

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
