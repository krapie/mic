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
| "Hey Claude, mic off" (or "mute") | The microphone stream is stopped. Turn it on with `mic toggle`, the VS Code status bar, or a key. With `mute_mode = "soft"` you can say "Hey Claude, mic on" instead. |

The dictation keywords are English ("hey claude", "send" or "send it", "cancel", "mute"). What you dictate
can be Korean, English, or both. Whisper's spelling of the wake phrase varies ("Hey Cloud", "Hey, Claude."),
so the config lists a few variants. Punctuation is ignored when matching.

Speech without the wake phrase is ignored. After a send, or after `active_timeout_s` of quiet,
you need the wake phrase again. Set `wake_required = false` for fully always-on dictation.

Safety rules: the send word only counts at the end of an utterance (or alone, with
`send_mode = "own_utterance"`), so "send the email to the team" is typed as text. Cancel and mute
only count when they are the whole utterance, so "cancel the old job" is typed as text too. Enter is never pressed when nothing was typed.

The VS Code extension adds voice commands for tabs and windows, in English and Korean.
See [vscode.md](vscode.md).

## Feedback

mic makes no sounds. In VS Code the status bar shows what it is doing (see [vscode.md](vscode.md)).
