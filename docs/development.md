# Development

```bash
uv run mic run-file speech.wav                  # full pipeline on a file
uv run mic simulate "Hey Claude, hello send"    # keyword machine only
uv run ruff check .                             # lint
uv run pytest                                   # daemon tests
(cd vscode && npm test)                         # extension tests
```

## Events protocol

`mic run --events` is how the VS Code extension drives the daemon. It prints one JSON object per line
prefixed with `@@mic ` (`ready`, `state`, `wake`, `heard`, `inject`, `typed`, `submitted`, `cleared`,
`command`, `tuned`, `activity`, `interrupting`, `error`, `already_running`, `input` (`ok`, `reason`:
`silent` or `no_audio`), `ignored` (`reason: "unfocused"`); `ready` carries the input `device` name) and reads commands from stdin (`toggle`, `mute`,
`unmute`, `cancel`, `send`, `forcestop`, `window 0|1`, `quit`). When stdin closes the daemon exits, so the
microphone is never left open after VS Code dies.

## Releasing the extension

Set the new `version` in `vscode/package.json`, commit, then push a matching tag:

```bash
git tag v0.5.4 && git push origin v0.5.4
```

`.github/workflows/release.yml` tests and packages the extension and attaches the `.vsix` to a GitHub
Release, then publishes it to the VS Code Marketplace under the `krapie` publisher. It fails if the tag
and the version differ. The Marketplace listing shows `vscode/README.md`.

## Branch protection

`main` is protected, and the maintainer keeps pushing to it directly: it requires the checks `lint and test daemon`, `test extension` and `cla-check` for pull requests, leaves
"include administrators" off, and blocks force pushes and branch deletion.
