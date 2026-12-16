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
`command`, `tuned`, `error`, `already_running`) and reads commands from stdin (`toggle`, `mute`,
`unmute`, `cancel`, `send`, `window 0|1`, `quit`). When stdin closes the daemon exits, so the
microphone is never left open after VS Code dies.

## Releasing the extension

Set the new `version` in `vscode/package.json`, commit, then push a matching tag:

```bash
git tag v0.5.1 && git push origin v0.5.1
```

`.github/workflows/release.yml` tests and packages the extension and attaches the `.vsix` to a GitHub
Release, then publishes it to the VS Code Marketplace under the `krapie` publisher. It fails if the tag
and the version differ. The Marketplace listing is public and shows `vscode/README.md`.

## Branch protection

Apply to `main` once the repository is public. The maintainer keeps pushing to `main` directly:
require the checks `lint and test daemon`, `test extension` and `cla-check` for pull requests, leave
"include administrators" off, and block force pushes and branch deletion.
