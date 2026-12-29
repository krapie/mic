# Changelog

Notable changes to the daemon and the VS Code extension. Versions follow the extension's tags.

## Unreleased

- mic turns its microphone off while Claude Code itself listens (a voice call or its dictation button) and on again
  afterwards, so your words are not typed into the chat as well (`audio.pause_for_claude`, on by default).
- Live text (`[live] enabled = true`, off by default, macOS 26 or later): your words appear while you speak, from the
  on-device macOS speech engine, and Whisper's text replaces them when the sentence is over. Run `mic live-setup` once.
- Fixed: a long sentence without the wake phrase was thrown away when speaking and transcribing it took longer than
  `active_timeout_s` or `conversation_s`. The time now runs until you start speaking.
- The log says why speech was ignored (`🚫 ignored: ...`): too quiet, nothing recognised, no wake phrase, not focused.
- `mic serve`: the dictation brain over HTTP for web apps, with `@krapie/mic-client` (browser capture, sentence
  detection, HTTP client, React hook). A Task-style web app gets the same keywords, undo, approve and auto-send.
  See `docs/serve.md` and `docs/protocol.md`.
- Whisper backends: `stt.backend = "auto" | "mlx" | "faster-whisper"`. faster-whisper runs on any CPU, so a Linux server
  needs no GPU. `mic transcribe` prints warm timings (`--repeat`).
- The pure logic moved to `mic.core` and `Session` is shared by the daemon and the service. No behavior change.
- A Dockerfile for the service and workflows for the npm package and the image.

## 0.6.1

- The status bar says when the microphone delivers nothing (`mic: only silence`, `mic: no input`) and when
  speech was ignored because VS Code was not focused (`mic: ignored`).
- The tooltip and the new `mic: Show status` command show which window runs the daemon, the microphone,
  whether it listens, the auto-send wait, and when speech was last heard or ignored.
- Shared windows show the owner's mute state and its `hearing` / `transcribing` phases (they used to show
  `mic off` while the owner heard speech).

## 0.6.0

- Sentences ending like a request ("~줘", "~주세요", "please") are sent after about 1 second.
- After a send you can keep talking for 30 seconds without "Hey Claude" (`conversation_s`).
- "방금 거 지워" / "undo that" removes only the last sentence.
- "no wait, ..." / "아니 잠깐 ..." interrupts Claude and types the rest.
- Voice approve, always allow and deny for permission prompts, with `mic hooks install`. The status bar
  shows "approval needed" and "Claude finished".
- "session 2" / "두 번째 세션" goes to that tab, "session 2, run the tests" also types; "next mode" presses Shift+Tab.
- "slash compact" types `/compact`; "at file daemon dot py" types `@daemon.py`.
- `stt.replacements` fixes words Whisper gets wrong. File and folder names of the focused VS Code project
  are added to the speech prompt.
- Extension: `mic: Install Claude Code hooks` and a welcome step for it.

## 0.5.7

- The extension is now called "mic for Claude Code", with a new icon and a welcome guide on first install.
- Faster send: the wait is counted from the end of your speech and overlaps the transcription, about 3
  seconds in total instead of about 6. The text stays visible for at least 0.8 seconds first.
- Transcription is about 0.65 seconds faster per sentence: `stt.mark_unsure_below` is now off by default.
- "보내줘" or "전송해줘" said alone sends immediately.
- The self-tuning wait ignores speech that starts after a long silence, and old tuning data is discarded.
- mic no longer plays any sound. The `ui.sounds` setting is gone.
- The log shows timings: `⏱ typed` and `⏱ sent` (seconds after you stopped talking) and `⏱ pause` for each pause.

## 0.5.5

- The extension sets mic up for you: it offers to download the daemon and install its dependencies.
- In VS Code, "cancel" clears the input without a config file.
- The log records when the extension starts and how the status bar changes.

## 0.5.4

- The VS Code extension runs on your own machine in Remote-SSH windows.

## 0.5.3

- "Hey Claude, stop" interrupts Claude Code. Korean phrases for mute and stop.
- Esc in VS Code force stops mic while it is busy: nothing is sent and the microphone goes off.

## 0.5.2

- The project is open source: MIT license, contribution and security documents, CI, lint and a CLA.
- The Marketplace page says where to get the daemon.

## 0.5.1

- Publish the extension to the VS Code Marketplace from version tags.

## 0.5.0

- First release: always-on dictation with a wake phrase, automatic send after a pause that adapts to
  the speaker, voice commands in English and Korean, status bar activity in VS Code.
