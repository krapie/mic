# Contributing

mic is MIT licensed and accepts contributions through GitHub pull requests. By participating you are
expected to follow the [Code of Conduct](./CODE_OF_CONDUCT.md).

## Flow

1. Fork the repository and create a topic branch off `main`.
2. Make your change and add tests for new behavior.
3. Run the checks below.
4. Open a pull request against `main`.
5. On your first pull request, sign the [CLA](./CLA.md): a bot comments with the sentence to reply with.
   You only do this once. Then add yourself to [AUTHORS](./AUTHORS).

## Setup

Requires an Apple Silicon Mac, [uv](https://docs.astral.sh/uv/) and Node.js 22 or newer (extension only).

```sh
git clone https://github.com/<you>/mic.git
cd mic
uv sync
```

## Checks

```sh
uv run ruff check .
uv run pytest
(cd vscode && npm test)
```

Tests never open the microphone, type into other apps or load the speech model. Keep it that way:
put logic in plain functions and replace the transcriber and injector in tests.

## Conventions

- Commit messages: a short subject saying what changed, then a body saying why.
- Comments explain why, not what.
- No formatter. Match the surrounding code; `ruff` checks correctness and import order only.
- Code, comments, docs and commit messages are in English. When you change README.md, update
  README.ko.md too.
- Privacy is a feature: audio is never written to disk and never goes to a third party. It leaves the machine
  only for a `mic serve` the user runs and trusts.

See [AGENTS.md](./AGENTS.md) for how the code is laid out.
