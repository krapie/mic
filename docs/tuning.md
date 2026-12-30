# Tuning and troubleshooting

## Auto-send wait

After you stop speaking, mic waits `keywords.auto_send_s` (3 seconds by default) and then presses Enter.
The wait is counted from the end of your speech, so it overlaps the transcription instead of adding to
it. The text always stays on screen for `keywords.auto_send_min_visible_s` (0.8 seconds) first, so Esc
or a click can still stop it. That makes about 3 seconds from the end of your sentence to the send.
Saying "send" or, alone, "보내줘" sends immediately. A sentence that ends like a request ("~줘",
"~주세요", "please", "thanks", see `keywords.cue_endings`) uses the shorter `keywords.auto_send_cue_s`
(1 second) instead, and so does a "slash ..." command. Set it to 0 to turn that off.

The wait tunes itself while you use mic. It measures the silences inside your dictation, and if you
resume within 2 seconds of an automatic send (without the wake phrase, and after a pause shorter than 6
seconds) it treats that as sent too early and waits longer. It starts from `keywords.auto_send_s`, moves a
little after each pause once it has 8 of them, stays between 1.5 and 8 seconds, and holds once it has
converged. Look for `⏱` lines in the log. Only durations are stored, in `~/.cache/mic/tuning.json`; delete
that file to start over, or set `keywords.auto_send_adaptive = false` to keep a fixed wait. A wait below
about 3 seconds changes little, because transcription (about 1.5 seconds) plus the visible time is the floor.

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
| Odd words in the text | Set `stt.mark_unsure_below = 0.5` to log `⚠ unsure` words (it makes every transcription about 0.65 s slower). Whisper can also be wrong without doubting itself |

## Known limits

- "send" is an ordinary word. If you end a real sentence with it ("please resend", "go ahead and send"),
  it submits. Use `send_mode = "own_utterance"` and say "send" alone after a pause if that bites you.
- With a wake phrase, only the ones listed in `keywords.wake` count. A bare "claude" there also catches sentences that begin with "Claude Code".
- Clearing uses Ctrl+U, which removes the current line. Multi-line prompts are not fully cleared.
- Each utterance is transcribed after you pause, so text appears about 1 to 2 seconds after you stop talking.
- Without a wake phrase, everything said in the room while the microphone is on is typed and sent. Set one if people talk around you. Say "mute" or run `mic toggle` when you need privacy.
