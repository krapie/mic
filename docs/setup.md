# Setup

## Install

From VS Code the extension can do this for you: see [vscode.md](vscode.md).

Requires an Apple Silicon Mac, [uv](https://docs.astral.sh/uv/), and `ffmpeg` (only for the
file-based commands). The first run downloads the Whisper model (about 1.5 GB).

```bash
cd mic
uv sync
cp config.example.toml config.toml
uv run mic check
```

Grant the app you run it from (Terminal, iTerm, VS Code) Microphone access. For paste mode it also
needs Accessibility (System Settings, Privacy & Security).

## Pick an output

**tmux (most reliable, CLI only).** Run Claude Code inside tmux and point at its pane:

```bash
tmux new -s claude        # start claude inside this session
# config.toml
[output]
tmux_target = "claude:0.0"
```

Text goes straight to the pane, so window focus does not matter.

**Paste (works with the VS Code extension).** Leave `tmux_target` empty. The daemon copies the text,
presses Cmd+V and Return in the frontmost app, and restores your clipboard. It refuses to type unless
the frontmost app is in `output.allowed_apps`, so a stray utterance cannot land in your browser.
Keep the Claude Code input focused.

Try it without speaking: `uv run mic test-inject "hello" --submit`.

## Run

```bash
uv run mic run --dry-run   # show what it hears and would do, type nothing
uv run mic run             # the real thing
uv run mic toggle          # mute / unmute the running daemon
```

Start at login with launchd:

```bash
uv run mic install-service
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/dev.mic.plist
```

Logs go to `~/Library/Logs/mic.log`. The first launch under launchd asks for microphone
access again, because it is a different process than your terminal.
