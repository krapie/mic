# Architecture

```
microphone -> Silero VAD -> segmenter -> MLX Whisper -> keyword machine -> injector -> Claude Code
                                                              |
                                           events (stdout) <--+--> commands (stdin)
                                                  VS Code extension
```

| Path | Responsibility |
|---|---|
| `src/mic/daemon.py` | The loop: audio in, transcription worker, actions, events |
| `src/mic/segmenter.py` | Cuts the audio stream into utterances |
| `src/mic/stt.py` | Whisper, hallucination filter, unsure words |
| `src/mic/keywords.py` | Wake, send, cancel, mute and editor commands as a state machine |
| `src/mic/injector.py` | Typing into an app (paste) or a tmux pane |
| `src/mic/pauses.py` | Learns the auto-send wait from your pauses |
| `src/mic/config.py` | Settings and defaults |
| `src/mic/cli.py` | The `mic` command |
| `vscode/extension.js` | Runs the daemon, status bar, windows and tabs |
| `vscode/lib.js` | Logic without the `vscode` API, covered by tests |

## Principles

- Local only: no server, no stored audio.
- Do nothing when unsure: without the wake phrase, or without the right window focused, nothing is typed.
- One daemon per user. VS Code windows share it through small files in `~/.cache/mic/`.
