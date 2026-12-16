# mic

Always-on local voice dictation for Claude Code. It listens to your microphone, transcribes
speech on your Mac with Whisper, and types it into Claude Code. A spoken keyword presses Enter.
You can dictate in Korean and English in the same session. The keywords are English.

Nothing leaves your machine and no audio is written to disk. Only the transcribed text is
logged, and you can turn that off with `ui.log_transcripts = false`.

```
mic -> Silero VAD -> utterance -> MLX Whisper -> keyword machine -> tmux / paste -> Claude Code
```

## How you talk to it

With the defaults (`wake_required = true`):

| You say | What happens |
|---|---|
| "Hey Claude, 로그인 버그 고쳐줘" | Wake phrase, then the text is typed into the prompt |
| "테스트도 추가해줘" | More text is appended while the session is active |
| "...and run the tests, send" | Text is typed and Enter is pressed (the word "send" is removed) |
| "Hey Claude, cancel" | The input line is cleared |
| "Hey Claude, mic off" (or "mute") | The microphone stream is stopped. Turn it on with `mic toggle`, the VS Code status bar, or a key. With `mute_mode = "soft"` you can say "Hey Claude, mic on" instead. |

The keywords are English only ("hey claude", "send" or "send it", "cancel", "mute"). What you dictate
can be Korean, English, or both. Whisper's spelling of the wake phrase varies ("Hey Cloud", "Hey, Claude."),
so the config lists a few variants. Punctuation is ignored when matching.

Speech without the wake phrase is ignored. After a send, or after `active_timeout_s` of quiet,
you need the wake phrase again. Set `wake_required = false` for fully always-on dictation.

Safety rules: the send word only counts at the end of an utterance (or alone, with
`send_mode = "own_utterance"`), so "send the email to the team" is typed as text. Cancel and mute
only count when they are the whole utterance, so "cancel the old job" is typed as text too. Enter is never pressed when nothing was typed.

## Install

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

## VS Code extension

The extension in [vscode/](vscode/) runs this daemon from inside VS Code (status bar, mute and cancel commands,
no Terminal window). Through it you can also say "Hey Claude, next session", "previous session",
"new session" or "next window". It uses `mic run --events`: JSON events on stdout (prefix `@@mic `) and commands on stdin
(`toggle`, `mute`, `unmute`, `cancel`, `send`, `window 0|1`, `quit`). The daemon exits when stdin closes.

## Tuning

The auto-send wait tunes itself while you use mic. It measures the silences inside your dictation,
and if you resume within 4 seconds of an automatic send (without the wake phrase) it treats that as
sent too early and waits longer. It starts from `keywords.auto_send_s`, moves a little after each
pause once it has 8 of them, stays between 1.5 and 8 seconds, and holds once it has converged.
Look for `⏱` lines in the log. Only durations are stored, in `~/.cache/mic/tuning.json`; delete that
file to start over, or set `keywords.auto_send_adaptive = false` to keep a fixed wait.

| Symptom | Try |
|---|---|
| Cuts you off mid-sentence | Raise `audio.end_silence_ms` (900 to 1200) |
| Room noise starts utterances | Run `mic calibrate`, raise `audio.vad_threshold` / `min_rms` |
| Your voice is missed | Lower `audio.vad_threshold`, move closer to the mic |
| Wrong language on short phrases | Set `stt.language = "ko"` or `"en"` |
| Wake or send word not recognized | Add the spelling Whisper actually produced to the keyword list (see `run --dry-run`) |
| Accidental sends | `keywords.send_mode = "own_utterance"` |
| Jargon misheard | Add words to `stt.initial_prompt` |

Debug without a microphone:

```bash
uv run mic run-file speech.wav     # full pipeline on a file
uv run mic simulate "Hey Claude, hello send"   # keyword machine only
uv run pytest
```

## Known limits

- "send" is an ordinary word. If you end a real sentence with it ("please resend", "go ahead and send"),
  it submits. Use `send_mode = "own_utterance"` and say "send" alone after a pause if that bites you.
- The bare word "Claude" does not wake it; only "hey claude" and its listed variants do.
- Clearing uses Ctrl+U, which removes the current line. Multi-line prompts are not fully cleared.
- Each utterance is transcribed after you pause, so text appears about 1 to 2 seconds after you stop talking.
- An always-on microphone picks up other people in the room. Say "Hey Claude, mute" or run `mic toggle` when you need privacy.
