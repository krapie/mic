# VS Code extension (mic-voice)

Runs the `mic` voice daemon from inside VS Code, so you do not need a Terminal window.

- Starts the daemon when VS Code starts and stops it when VS Code closes.
- Status bar item: `mic` (waiting), `hearing`, `transcribing`, `heard`, `sending in 3s`, `mic muted`,
  `mic off`. `hearing` follows any speech near the microphone; `heard` or the countdown only appear for
  speech meant for mic.
- Click the status bar item to mute or unmute. While text is waiting to be sent, a click discards it.
- Focuses the Claude Code input (`claude-vscode.focus`) right before text is typed.
- Works in Remote-SSH windows. The extension is a UI extension: it and the daemon run on your Mac,
  and nothing is installed on the server.
- Refuses to type when the VS Code window is not focused.
- **Esc force stops.** While mic is hearing, transcribing or counting down to a send, Esc discards it
  and turns the microphone off. Otherwise Esc does what it always does. Rebind or remove
  `mic.forceStop` in Keyboard Shortcuts.

## Voice commands for the editor

Say them alone after "Hey Claude" (inside a longer sentence they are typed as text). "please" and
Korean endings such as "으로 가 줘" are accepted.

| You say | What happens |
|---|---|
| "next session" / "previous session" ("다음 세션" / "이전 세션") | Claude Code tab to the right / left, wrapping around (with a single tab: newer / older session) |
| "new session" ("새 세션") | New Claude Code session in a new tab |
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
code --install-extension krapie.mic-voice
```

Reload VS Code. If the mic daemon is not on the machine, the extension offers to set it up: it clones
the repository into `~/mic` and runs `uv sync`. This needs `git` and `uv`. You can also run
`mic: Set up (download the voice engine)` from the Command Palette. An existing install in
`~/Downloads/mic` or `~/mic` is found automatically.

You can also install the `.vsix` from a [release](https://github.com/krapie/mic/releases), or build it:

```bash
cd vscode && npm run package && code --install-extension mic-voice-*.vsix
```

Reload open VS Code windows afterwards. Only one daemon can run at a time. If you started one in
Terminal, quit it so the extension can own it.

## Permissions

The daemon runs as a child of VS Code, so macOS asks for the permissions on **Visual Studio Code**:
Microphone, and Accessibility (the daemon pastes the text and presses Enter). If typing does nothing,
check System Settings, Privacy & Security, Accessibility, then quit and reopen VS Code.

## Settings

| Setting | Default | |
|---|---|---|
| `mic.projectPath` | empty | Folder of the daemon project. Empty = an existing `~/Downloads/mic` or `~/mic`, else `~/mic` |
| `mic.uvPath` | auto | Path to `uv` |
| `mic.configPath` | empty | Daemon config. Empty = `config.toml` in the project folder |
| `mic.autoStart` | on | Start with VS Code |
| `mic.focusClaudeInput` | on | Focus the Claude input before typing |
| `mic.restartOnCrash` | on | Restart after a crash, at most 3 times a minute |

The daemon protocol and tests are described in [development.md](development.md).
