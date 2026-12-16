# mic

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
| "Hey Claude, mic off" | Turns the microphone off |
| "Hey Claude, next session" / "이전 세션" | Switches Claude Code tabs (VS Code) |
| "Hey Claude, new session" / "새 세션" | Opens a new session (VS Code) |
| "Hey Claude, next window" / "다음 창" | Switches VS Code windows |

## Documentation

- [Using mic](docs/usage.md): phrases, safety rules, feedback
- [Setup](docs/setup.md): install, output modes, running at login
- [VS Code extension](docs/vscode.md): voice commands, settings, permissions
- [Tuning and troubleshooting](docs/tuning.md): auto-send wait, common problems, known limits
- [Development](docs/development.md): tests and the events protocol
