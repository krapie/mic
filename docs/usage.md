# Using mic

## How you talk to it

Turn the microphone on (click `mic muted` in the VS Code status bar, or run `mic toggle`) and speak. Everything you
say is typed and, after a pause, sent. The microphone starts off (`audio.start_muted`).

## Wake phrase (optional)

To leave the microphone on all day, set a wake phrase: `mic.wakePhrase` in the VS Code settings (for example
`Claude`), `mic run --wake "Claude"`, or `wake_required = true` in `config.toml`. Then only speech that starts with it
counts, and the microphone is on from the start.

## What you can say

"Hey Claude" is only needed if you set it as the wake phrase; the rest works the same without it.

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

With a wake phrase, speech without it is ignored. After a send you can keep talking without it for
`conversation_s` (30 seconds); each sentence you say extends that. After that, or after `active_timeout_s`
(20 seconds) following the wake phrase, you need it again. What counts is when you start
speaking, so a long sentence is fine. Set `conversation_s = 0` if background talk gets typed.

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
