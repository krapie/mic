# Changelog

Notable changes to the daemon and the VS Code extension. Versions follow the extension's tags.

## Unreleased

- mic no longer plays any sound. The `ui.sounds` setting is gone.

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
