# VS Code extension (mic-voice)

Runs the `mic` voice daemon from inside VS Code, so you do not need a Terminal window.

- Starts the daemon when VS Code starts and stops it when VS Code closes.
- Status bar item: `mic` (waiting), `hearing`, `transcribing`, `heard`, `sending in 3s`, `mic muted`,
  `mic off`. `hearing` follows any speech near the microphone; `heard` or the countdown only appear for
  speech meant for mic.
- Problems show there too: `mic: only silence` (the microphone sends exact silence for 10 seconds, usually a
  missing microphone permission), `mic: no input` (no audio for 4 seconds, usually an unplugged or switched
  device) and, for 8 seconds, `mic: ignored` when you spoke while VS Code was not the focused window.
- Colors: green text while listening, red text while hearing, blue while transcribing, a yellow background
  while text waits to be sent or an approval waits, a red background when the microphone is muted or not
  delivering sound, grey when the daemon is off. `mic.statusColors` turns them off.
- Hover the item for the details: which window runs the daemon, the microphone, whether it listens, the
  auto-send wait, and when speech was last heard or ignored. `mic: Show status` prints the same to the log.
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

| "session 2", "second session", "두 번째 세션", "세션 2" | Go to that Claude Code tab (by position, counting all windows' groups in order) |
| "session 2, run the tests" | Go to that tab, then type the rest (needs the comma Whisper writes after the number) |
| "next mode" ("다음 모드") | Shift+Tab in Claude Code: cycle plan, edit and default mode |

Text that has not been sent yet stays in the old session's input and is not submitted.

## Approve and deny by voice

When Claude Code asks for permission, say "Hey Claude, approve" ("허용"), "always allow" ("항상 허용") or
"deny" ("거부"). mic presses `1`, `2` or Esc for you. These words only act while a permission prompt is
open: otherwise nothing is pressed and the log says so, so a stray "1" never lands in your chat.

To know that, mic needs small hooks in `~/.claude/settings.json`. Run `mic: Install Claude Code hooks`
(or `mic hooks install` in the project folder) once and restart your Claude Code sessions. It asks first,
keeps your other settings and saves the old file as `settings.json.mic-backup`. `mic hooks remove` undoes it.
The hooks are plain shell commands that write two marker files in `~/.cache/mic`. With several sessions
running at once, any session's tool call clears the "approval needed" mark, so it can disappear early.

With the hooks installed the status bar also shows `approval needed` and, for 15 seconds, `Claude finished`.
Deny presses Esc, which also stops the current turn. The keys can be changed under `[output]`
(`approve_key`, `approve_always_key`, `deny_key`).

## Several windows

One window runs the daemon; the others show `mic (shared)`, or `mic muted (shared)` when its microphone is off,
and the same `hearing` / `transcribing` / countdown as the owner. The tooltip names the window that runs it.
Speech goes to whichever VS Code window is focused; when no VS Code window is focused nothing is typed (the
status bar says `mic: ignored`). If the owning window closes another one takes over.

## Commands

| Command | What it does |
|---|---|
| `mic: Toggle microphone on/off` | Hard mute: the microphone stream is stopped |
| `mic: Turn microphone off` / `on` | Explicit versions of the toggle |
| `mic: Discard the text waiting to be sent` | Clears the input and cancels the auto-send |
| `mic: Send the waiting text now` | Presses Enter immediately |
| `mic: Start listening` / `Stop the daemon` | Manage the daemon |
| `mic: Show log` | Output panel with transcripts and daemon messages |
| `mic: Show status` | Where the daemon runs, the microphone, listening or not, last heard and ignored |
| `mic: Install Claude Code hooks` | Adds the hooks behind voice approve and the status bar hints (asks first) |
| `mic: Open the welcome guide` | The getting started pages |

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
| `mic.statusColors` | on | Color the status bar item (see above) |
| `mic.autoStart` | on | Start with VS Code |
| `mic.focusClaudeInput` | on | Focus the Claude input before typing |
| `mic.restartOnCrash` | on | Restart after a crash, at most 3 times a minute |

The daemon protocol and tests are described in [development.md](development.md).
