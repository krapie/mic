# AGENTS.md

Orientation for AI coding agents. Humans should start with [README.md](./README.md) and [docs/](./docs).

## What this is

mic is a local voice dictation daemon for Claude Code (Python, macOS, Apple Silicon) with a VS Code
extension (plain JavaScript, no build step, no runtime dependencies) that runs it.

## Checks

`uv run ruff check .`, `uv run pytest`, `cd vscode && npm test`. See [CONTRIBUTING.md](./CONTRIBUTING.md).

## Layout

See [docs/architecture.md](./docs/architecture.md).

## Rules that are easy to break

- Never write audio to disk or send anything off the machine.
- Never press Enter when nothing was typed, or type when the target is not focused.
- `keywords.py` and `segmenter.py` are pure logic. Keep audio, clock and keyboard access out of them.
- A new config field also goes into `config.example.toml`; its values must equal the defaults.
- Only one daemon may run (a file lock). Do not remove it.
- The extension talks to the daemon only through the events protocol in
  [docs/development.md](./docs/development.md). Pure helpers live in `vscode/lib.js` so tests can run them.
- Releases are tags `v<version>` matching `vscode/package.json`; pushing one publishes to the public
  Marketplace.
