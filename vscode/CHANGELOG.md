# Changelog

## 0.7.0

- Needs the new daemon: run `git -C ~/mic pull` (or in your `mic.projectPath`) and restart mic. Until then the wake
  phrase stays "Hey Claude".
- No wake phrase by default: turn the microphone on and speak. It now starts off. To keep "Hey Claude", set
  `mic.wakePhrase`.

## 0.6.1

- Status bar: `mic: only silence`, `mic: no input` and `mic: ignored` (VS Code was not focused).
- Hover for details, or run `mic: Show status`: which window runs the daemon, microphone, last heard.
- Shared windows show the owner's mute and phases instead of `mic (shared)` or `mic off`.

## 0.6.0

- `mic: Install Claude Code hooks`: lets mic know when Claude Code asks for permission, so you can say
  "approve", "always allow" or "deny". The status bar shows "approval needed" and "Claude finished".
- Voice: "session 2" goes to that tab, "next mode" presses Shift+Tab, "no wait, ..." interrupts and types.
- The focused project's file names are sent to the daemon to help it hear your words.
- A welcome step for approving by voice.
## 0.5.7

- Renamed to "mic for Claude Code", with a new icon.
- A welcome guide opens on first install (`mic: Open the welcome guide`).

## 0.5.5

- Offers to download and set up the mic daemon on first start (`mic: Set up`).
- `mic.projectPath` is empty by default: an existing install is found, new ones go to `~/mic`.

## 0.5.4

- Works in Remote-SSH windows: the extension runs on your machine, where the microphone is.

## 0.5.3

- Esc force stops mic while it is hearing, transcribing or about to send.

## 0.5.2

- The page explains how to install the daemon, now that the repository is public.

## 0.5.1

- First Marketplace release.

## 0.5.0

- "new session" opens a new tab. Status bar shows hearing, transcribing and heard.
