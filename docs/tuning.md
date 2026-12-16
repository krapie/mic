# Tuning and troubleshooting

## Auto-send wait

The auto-send wait tunes itself while you use mic. It measures the silences inside your dictation,
and if you resume within 4 seconds of an automatic send (without the wake phrase) it treats that as
sent too early and waits longer. It starts from `keywords.auto_send_s`, moves a little after each
pause once it has 8 of them, stays between 1.5 and 8 seconds, and holds once it has converged.
Look for `⏱` lines in the log. Only durations are stored, in `~/.cache/mic/tuning.json`; delete that
file to start over, or set `keywords.auto_send_adaptive = false` to keep a fixed wait.

## Symptoms

| Symptom | Try |
|---|---|
| Cuts you off mid-sentence | Raise `audio.end_silence_ms` (900 to 1200) |
| Room noise starts utterances | Run `mic calibrate`, raise `audio.vad_threshold` / `min_rms` |
| Your voice is missed | Lower `audio.vad_threshold`, move closer to the mic |
| Wrong language on short phrases | Set `stt.language = "ko"` or `"en"` |
| Wake or send word not recognized | Add the spelling Whisper actually produced to the keyword list (see `run --dry-run`) |
| Accidental sends | `keywords.send_mode = "own_utterance"` |
| Jargon misheard | Add words to `stt.initial_prompt` |
| Odd words in the text | Look for `⚠ unsure` lines in the log (`stt.mark_unsure_below`). Whisper can also be wrong without doubting itself |

## Known limits

- "send" is an ordinary word. If you end a real sentence with it ("please resend", "go ahead and send"),
  it submits. Use `send_mode = "own_utterance"` and say "send" alone after a pause if that bites you.
- The bare word "Claude" does not wake it; only "hey claude" and its listed variants do.
- Clearing uses Ctrl+U, which removes the current line. Multi-line prompts are not fully cleared.
- Each utterance is transcribed after you pause, so text appears about 1 to 2 seconds after you stop talking.
- An always-on microphone picks up other people in the room. Say "Hey Claude, mute" or run `mic toggle` when you need privacy.
