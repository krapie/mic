# mic-voice (VS Code extension)

Runs the `mic` voice daemon from inside VS Code, so you do not need a Terminal window.

- Starts the daemon when VS Code starts and stops it when VS Code closes.
- Status bar item: `mic` (listening), `mic muted`, `sending in 3s`, `mic off`.
- Click the status bar item to mute or unmute. While text is waiting to be sent, a click discards it.
- Focuses the Claude Code input (`claude-vscode.focus`) right before text is typed.
- Refuses to type when the VS Code window is not focused.

## Voice commands for the editor

Say them alone after "Hey Claude" (inside a longer sentence they are typed as text).

| You say | What happens |
|---|---|
| "next session" / "previous session" ("다음 세션" / "이전 세션") | Claude Code tab to the right / left, wrapping around (with a single tab: newer / older session) |
| "new session" ("새 세션") | New Claude Code session |
| "next window" ("다음 창") | Cycle VS Code windows (Cmd+backtick) |

Text that has not been sent yet stays in the old session's input and is not submitted.

## Several windows

One window runs the daemon; the others show `mic (shared)`. Speech goes to whichever VS Code window is
focused, and if the owning window closes another one takes over.

## Commands

| Command | What it does |
|---|---|
| `mic: Toggle microphone on/off` | Hard mute: the microphone stream is stopped |
| `mic: Turn microphone off` / `on` | Explicit versions of the toggle |
| `mic: Discard the text waiting to be sent` | Clears the input and cancels the auto-send |
| `mic: Send the waiting text now` | Presses Enter immediately |
| `mic: Start listening` / `Stop the daemon` | Manage the daemon |
| `mic: Show log` | Output panel with transcripts and daemon messages |

Bind keys in Keyboard Shortcuts, for example:

```json
{ "key": "ctrl+alt+m", "command": "mic.toggleMute" }
```

You can also say "Hey Claude, mic off". Turning it back on is done from the status bar, a command or
a key, because a hard-muted microphone cannot hear you. Set `mute_mode = "soft"` in the daemon's
`config.toml` if you want to say "Hey Claude, mic on" instead (the mic stays open but ignores
everything else and logs nothing).

## Install

```bash
cd ~/Downloads/mic/vscode
npm run package                 # creates mic-voice-0.3.0.vsix
code --install-extension mic-voice-0.3.0.vsix
```

Only one daemon can run at a time (the daemon holds a lock). If one is already running, in Terminal or in another VS Code window, the status bar shows `mic (other window)` and the new one exits. Quit the Terminal one if you want the extension to own it.

## Permissions

The daemon runs as a child of VS Code, so macOS asks for the permissions on **Visual Studio Code**:
Microphone, and Accessibility (the daemon pastes the text and presses Enter). If typing does nothing,
check System Settings, Privacy & Security, Accessibility, then quit and reopen VS Code.

## Settings

| Setting | Default | |
|---|---|---|
| `mic.projectPath` | `~/Downloads/mic` | Folder of the daemon project |
| `mic.uvPath` | auto | Path to `uv` |
| `mic.configPath` | empty | Daemon config. Empty = `config.toml` in the project folder |
| `mic.autoStart` | on | Start with VS Code |
| `mic.focusClaudeInput` | on | Focus the Claude input before typing |
| `mic.restartOnCrash` | on | Restart after a crash, at most 3 times a minute |

## How it talks to the daemon

The daemon runs with `mic run --events`. It prints one JSON object per line prefixed with `@@mic `
(`ready`, `state`, `inject`, `typed`, `submitted`, `cleared`, `heard`, `error`) and reads commands from
stdin (`toggle`, `mute`, `unmute`, `cancel`, `send`, `window 0|1`, `quit`). When stdin closes the daemon
exits, so the microphone is never left open after VS Code dies.

## Development

```bash
npm test
```
