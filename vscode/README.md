# mic: voice dictation for Claude Code

Runs the `mic` voice daemon from inside VS Code. You say "Hey Claude, ...", the speech is transcribed
on your Mac with Whisper, typed into Claude Code and sent after a short pause.

**This extension does not work on its own.** It needs the `mic` daemon project on your machine
(`mic.projectPath`, default `~/Downloads/mic`), which is not publicly available at the moment.
Requires an Apple Silicon Mac, `uv` and the Claude Code extension.

## Features

- Status bar: waiting, hearing, transcribing, heard, sending countdown, muted.
- Voice commands in English or Korean: switch Claude Code tabs, open a new session, switch windows.
- Click the status bar item to mute, or to discard text before it is sent.
