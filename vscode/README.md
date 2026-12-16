# mic: voice dictation for Claude Code

Runs the `mic` voice daemon from inside VS Code. You say "Hey Claude, ...", the speech is transcribed
on your Mac with Whisper, typed into Claude Code and sent after a short pause.

**This extension does not work on its own.** It runs the `mic` daemon from
[github.com/krapie/mic](https://github.com/krapie/mic), which has to be on your machine:

```bash
git clone https://github.com/krapie/mic.git ~/Downloads/mic
cd ~/Downloads/mic && uv sync && cp config.example.toml config.toml
```

Requires an Apple Silicon Mac, [uv](https://docs.astral.sh/uv/) and the Claude Code extension. If you
clone it elsewhere, set `mic.projectPath`.

In Remote-SSH windows everything runs on your Mac. Nothing is installed on the server.

## Features

- Status bar: waiting, hearing, transcribing, heard, sending countdown, muted.
- Voice commands in English or Korean: switch Claude Code tabs, open a new session, switch windows.
- Click the status bar item to mute, or to discard text before it is sent.
- Esc force stops while mic is busy.
