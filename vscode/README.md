# mic for Claude Code

Talk to Claude Code. Runs the `mic` voice daemon from inside VS Code. Turn the microphone on and speak: it is transcribed
on your Mac with Whisper, typed into Claude Code and sent after a short pause.

The extension runs the `mic` daemon from [github.com/krapie/mic](https://github.com/krapie/mic). On first
start it offers to download it into `~/mic` for you (`git clone` and `uv sync`), so you need
[git](https://git-scm.com/downloads), [uv](https://docs.astral.sh/uv/), an Apple Silicon Mac and the Claude
Code extension. The first start also downloads the speech model, about 1.5 GB. Set `mic.projectPath` to
use another folder.

In Remote-SSH windows everything runs on your Mac. Nothing is installed on the server.

## Features

- No wake phrase needed. To leave the microphone on all day, set one in `mic.wakePhrase`, for example "Claude".
- Status bar: waiting, hearing, transcribing, heard, sending countdown, muted.
- Voice commands in English or Korean: switch Claude Code tabs, open a new session, switch windows.
- Click the status bar item to mute, or to discard text before it is sent.
- Esc force stops while mic is busy.
