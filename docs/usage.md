# Using mic

## How you talk to it

With the defaults (`wake_required = true`):

| You say | What happens |
|---|---|
| "Hey Claude, 로그인 버그 고쳐줘" | Wake phrase, then the text is typed into the prompt |
| "테스트도 추가해줘" | More text is appended while the session is active |
| "...and run the tests, send" | Text is typed and Enter is pressed (the word "send" is removed) |
| "Hey Claude, cancel" | The input line is cleared |
| "보내줘" or "전송해줘", alone | Sends right away. At the end of a sentence it is typed as text |
| "Hey Claude, stop" (or "멈춰", "그만") | Presses Esc to interrupt Claude Code; unsent text is not sent |
| A sentence ending in "~줘", "~주세요" or "please" | Sent after about 1 second instead of 3 (`auto_send_cue_s`) |
| "방금 거 지워" or "undo that" | Removes only your last sentence and keeps the ones before it |
| "no wait, ..." or "아니 잠깐 ..." | Presses Esc to interrupt Claude, then types the rest of the sentence |
| "slash compact" | Types `/compact` and sends it soon |
| "look at file daemon dot py" | Types `look @daemon.py` |
| "Hey Claude, mic off" (or "mute") | The microphone stream is stopped. Turn it on with `mic toggle`, the VS Code status bar, or a key. With `mute_mode = "soft"` you can say "Hey Claude, mic on" instead. |

The dictation keywords are English ("hey claude", "send" or "send it", "cancel", "mute"). What you dictate
can be Korean, English, or both. Whisper's spelling of the wake phrase varies ("Hey Cloud", "Hey, Claude."),
so the config lists a few variants. Punctuation is ignored when matching.

Speech without the wake phrase is ignored. After a send you can keep talking without it for
`conversation_s` (30 seconds); each sentence you say extends that. After that, or after `active_timeout_s`
(20 seconds) following the wake phrase, you need it again. What counts is when you start
speaking, so a long sentence is fine. Set `conversation_s = 0` if background talk gets typed, or
`wake_required = false` for fully always-on dictation.

## Words while you speak

With live text the words appear a fraction of a second behind your voice instead of after the sentence. It needs macOS 26
or later and the Xcode Command Line Tools:

```bash
uv run mic live-setup      # builds a small helper and lets macOS download its speech model
```

Then set `enabled = true` under `[live]` in `config.toml` and restart mic. The audio stays on your Mac. The macOS
engine writes English words inside Korean in Hangul ("푸쉬"); when the sentence is over, Whisper's text ("push")
replaces it. If you leave the VS Code window in the middle of a sentence, the unfinished words stay in the input. Control phrases such as "next session" are not shown. mic corrects
its own text with backspace, so do not type in the input while you speak.

## Voice calls

Claude Code has its own voice call and dictation button. While one of them uses the microphone, mic turns its own
off and shows `mic paused`; it comes back when they are done. If you had muted mic yourself, it stays muted.

## Fixing words

Words Whisper keeps getting wrong can be fixed for good: `[stt.replacements]` in `config.toml`, for
example `"clod code" = "Claude Code"`. In VS Code mic also adds the file and folder names of the focused
project to Whisper's prompt (names only, never contents), so your project's words are heard right.

Safety rules: the send word only counts at the end of an utterance (or alone, with
`send_mode = "own_utterance"`), so "send the email to the team" is typed as text. Cancel and mute
only count when they are the whole utterance, so "cancel the old job" is typed as text too. Enter is never pressed when nothing was typed.

The VS Code extension adds voice commands for tabs and windows, in English and Korean.
See [vscode.md](vscode.md).

## Feedback

mic makes no sounds. In VS Code the status bar shows what it is doing (see [vscode.md](vscode.md)).
