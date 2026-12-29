# Architecture

```
                 core (pure logic): segmenter, Session = keyword machine + pause tuner, text fixes
                                          ^                          ^
   adapters:   desktop daemon ------------+--- VS Code events ------+--- mic serve (HTTP)
               mic, VAD, Whisper,          stdout/stdin             browser: capture + POST
               paste or tmux injector      (the extension)          (packages/client)
```

The desktop path is `microphone -> Silero VAD -> segmenter -> Whisper -> Session -> injector`. The web path is
`browser mic -> client VAD -> POST /v1/utterance -> Whisper -> Session -> actions in the reply`.

| Path | Responsibility |
|---|---|
| `src/mic/core/` | Pure logic, no audio, keyboard, clock or network: `segmenter`, `keywords`, `pauses`, `textfix`, `session` |
| `src/mic/core/session.py` | One person's dictation: the keyword machine plus pause learning; text in, actions out |
| `src/mic/daemon.py` | The desktop loop: audio in, transcription worker, applying actions, events |
| `src/mic/serve.py` | `mic serve`: the same Session over HTTP for a web app ([protocol](protocol.md), [serve](serve.md)) |
| `src/mic/stt/` | Whisper backends (`mlx`, `faster-whisper`), hallucination filter, unsure words |
| `src/mic/live/` | Optional live text: a Swift helper around the macOS speech engine, and its Python side |
| `src/mic/injector.py` | Typing into an app (paste) or a tmux pane |
| `src/mic/micuse.py` | Whether Claude itself uses the microphone (voice call, dictation) |
| `src/mic/vocab.py`, `hooks.py` | Project words for the prompt; Claude Code hooks for voice approve |
| `packages/client/` | `@krapie/mic-client`: browser capture, sentence detection, HTTP client, React hook |
| `src/mic/config.py` | Settings and defaults |
| `src/mic/cli.py` | The `mic` command |
| `vscode/extension.js` | Runs the daemon, status bar, windows and tabs |
| `vscode/lib.js` | Logic without the `vscode` API, covered by tests |

## Principles

- Local by default, no stored audio. `mic serve` is opt-in, runs where you choose and holds audio in memory only.
- Do nothing when unsure: without the wake phrase, or without the right window focused, nothing is typed.
- One daemon per user. VS Code windows share it through small files in `~/.cache/mic/`.
