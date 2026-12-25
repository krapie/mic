# mic serve: speech to text for a web app

`mic serve` lets a web page use mic. The page captures the microphone and posts each sentence; the service
transcribes it, runs the same keyword machine as the desktop daemon and answers with actions (type, send, undo,
approve ...). See [protocol.md](protocol.md). The browser side is [`@krapie/mic-client`](../packages/client).

Audio rule: sound only goes to a machine you run and trust. Without `mic serve`, nothing changes: the desktop
daemon and the VS Code extension still keep everything on your Mac. Audio is never written to disk or logged,
and what was heard is not logged unless you pass `--log-transcripts`.

## Run it

```bash
export MIC_SERVE_TOKEN=$(openssl rand -hex 24)
uv run mic serve --host 0.0.0.0 --port 8765
```

- Without `--host` it listens on this machine only. On any other address it refuses to start without a token.
- Put it behind your own server, as the Task app does: the browser talks to your app (which checks who it is),
  and your app talks to `mic serve` with the token. Do not expose `mic serve` to the internet directly.
- `--token-file path` reads the token from a file instead of the environment.

With Docker (no GPU needed):

```bash
docker build -t mic-serve .
docker run -p 127.0.0.1:8765:8765 -e MIC_SERVE_TOKEN=... -e MIC_FASTER_MODEL=base \
  -v mic-cache:/home/mic/.cache mic-serve
```

The volume keeps the model download and the learned pause between restarts. Tagging `serve-v0.1.0` publishes the
image to `ghcr.io/<owner>/mic-serve` (`.github/workflows/serve-image.yml`).

## Which model, and do I need a GPU?

No GPU is needed. Whisper runs on a CPU; a GPU only makes it faster. On a Mac, `mic serve` uses MLX (Metal) like
the desktop daemon. Anywhere else it uses [faster-whisper](https://github.com/SYSTRAN/faster-whisper) on the CPU
(`stt.backend = "auto"` picks one).

The catch is speed. Whisper always processes a 30 second window, so the time per sentence depends on the model
and the CPU, not on how long you spoke. Measured on an Apple M-series CPU with 4 threads and `int8`, for a 3
second sentence:

| `faster_model` | time | note |
|---|---|---|
| `base` | 0.45 s | fastest usable; weaker with Korean and names |
| `small` | 1.3 s | good balance on a fast CPU |
| `large-v3-turbo` | too slow on a small CPU | needs a GPU or a fast many-core CPU |

A low-power CPU (for example an Intel N250: 4 cores, no GPU) is several times slower than that: expect `base`
to be usable and `small` to be borderline there. Measure on the machine itself before choosing:

```bash
uv run mic transcribe --repeat 3 some-sentence.wav     # prints the load time, then the time per decode
```

Both images include ffmpeg, so the same command runs inside a container, for example
`kubectl exec deploy/mic -- mic transcribe --repeat 3 /tmp/sentence.wav` on the GPU image.

Choose the model in `config.toml` (`[stt] faster_model = "base"`), or with `MIC_FASTER_MODEL` in a container.
If the server is too slow for the model you want, run `mic serve` on a faster machine (your Mac works, with
MLX and `large-v3-turbo`) and point the web app at it: the web side only needs a URL and a token.

### On an NVIDIA GPU

`Dockerfile.cuda` builds the same service with CUDA 12 and cuDNN 9 and bakes the model in (`large-v3-turbo` by
default, `--build-arg MODEL=...`), so a new machine starts without a download. It runs with
`faster_device = "cuda"` and `faster_compute = "float16"`. The host needs an NVIDIA driver for CUDA 12.6
(560 or newer). The `serve-v*` tag publishes it as `ghcr.io/<owner>/mic-serve:<version>-cuda`.

```bash
docker build -f Dockerfile.cuda -t mic-serve:cuda .
docker run --gpus all -p 127.0.0.1:8765:8765 -e MIC_SERVE_TOKEN=... mic-serve:cuda
```

Elsewhere `faster_device` stays `cpu` (the default); set it to `cuda` only where CUDA 12 and cuDNN 9 are
installed, with `faster_compute = "float16"` (`int8` is the CPU choice).

## Settings

`config.toml` works as for the desktop daemon (`[stt]`, `[keywords]`, `[audio]`). The keyword settings
(`conversation_s`, `auto_send_cue_s`, phrases) apply to every session; the auto-send wait is learned per session.
In a container these variables replace `[stt]` fields for `mic serve` and `mic transcribe`:
`MIC_STT_BACKEND`, `MIC_FASTER_MODEL`, `MIC_FASTER_COMPUTE`, `MIC_FASTER_DEVICE`, `MIC_LANGUAGE`.
Log lines start with a level word (`INFO`, `ERROR`). `stt.replacements` fixes words Whisper keeps getting wrong. `stt.initial_prompt` biases decoding; the client adds
its own `vocab` words to it.
