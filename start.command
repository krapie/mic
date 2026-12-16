#!/bin/zsh
# Double-click (or `open start.command`) to run voice-claude in Terminal.app.
# Terminal.app needs Microphone and Accessibility permission (System Settings, Privacy & Security).
cd "$(dirname "$0")" || exit 1
exec /opt/homebrew/bin/uv run voice-claude run
