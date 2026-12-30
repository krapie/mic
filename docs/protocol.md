# mic serve protocol (version 1)

`mic serve` is the dictation brain over HTTP. A client (the browser package in `packages/client`, or your own)
captures the microphone, cuts the audio into utterances and posts each one. The service answers with the
actions to apply. It never presses a key, and it keeps audio in memory for one request only.

All bodies are JSON except the audio. Every request except `GET /v1/health` needs
`Authorization: Bearer <token>` when the service was started with a token (it must be, on a network address).
Each reply carries `Connection: close`: a request is a connection.

## Session

`POST /v1/session`

```json
{ "session": "my-laptop", "capabilities": ["approval", "undo", "interrupt", "goto_session", "new_session"], "vocab": ["billing", "invoice"] }
```

Creates the session or updates it. The id is yours and should stay the same for a device: the service keeps the
learned auto-send pause under it (only durations are stored, in `~/.cache/mic/serve`). Characters other than
letters, digits and `_ . -` are removed.

- `capabilities`: what the client can do. A phrase for something not listed is plain text, not a command.
  Known names: `interrupt` ("stop", "no wait, ..."), `undo`, `approval`, `goto_session`, `next_session`,
  `previous_session`, `new_session`, `next_window`, `next_mode`. Omit the field to allow everything.
- `vocab`: up to 60 words that help the recognizer (project names, titles). Words only, they go into the Whisper prompt.

Reply: `{ "protocol": 1, "session": "my-laptop", "auto_send_s": 3.0, "wake_required": false, "wake": ["hey claude"] }`

## Utterance

`POST /v1/utterance` with the body being raw audio: 16 kHz, 16-bit little-endian, mono PCM, at most 2 MB.

| Header | Meaning |
|---|---|
| `X-Mic-Session` | the session id |
| `X-Mic-Duration-Ms` | length of the speech |
| `X-Mic-Ended-Ago-Ms` | how long ago the speech stopped (so the wait can count from there, whatever the upload takes) |

Reply:

```json
{ "actions": [{ "kind": "wake", "text": "" }, { "kind": "type", "text": "fix the login bug" }],
  "send_in_s": 0.8, "auto_send_s": 3.0, "text": "Hey Claude, fix the login bug", "stt_s": 1.4 }
```

`send_in_s` is the time until waiting text is sent by itself, or `null` when nothing waits. A quiet clip
answers `{"actions": [], "ignored": "quiet"}`.

## Tick

`POST /v1/tick` `{ "session": "..." }`. Call it when `send_in_s` has passed (and the person is not speaking). It
answers with `{ "actions": [...], "send_in_s": ... }`, containing `submit` (`text: "auto"`) when the wait is over,
and a new `send_in_s` if it is not over yet.

## Control

`POST /v1/control` `{ "session": "...", "command": "send" | "cancel" | "forcestop" }`: the buttons beside a
microphone. `send` and `cancel` only act when text is waiting. `forcestop` throws away utterances spoken before it.

## Actions

| kind | text | Do |
|---|---|---|
| `type` | words to append (with a leading space when it continues) | add to the prompt |
| `submit` | `"auto"` after a pause, empty for "send" | send the prompt |
| `clear` | | empty the prompt |
| `undo` | what the prompt should hold now | replace the prompt |
| `interrupt` | | stop the agent that is answering |
| `approval` | `approve`, `always` or `deny` | answer the pending permission request |
| `command` | `next_session`, `previous_session`, `new_session`, `goto_session:<n>`, `next_window`, `next_mode` | move around |
| `mute` | | stop listening |
| `wake`, `unmute` | | informational |

Unknown kinds must be ignored: newer services add more.

## Other endpoints

- `GET /v1/health` (no auth): `{ "ok": true, "protocol": 1 }`
- `GET /v1/info`: `{ "protocol": 1, "backend": "faster-whisper", "model": "small" }`

Errors are `{ "error": "..." }` with 400 (bad request), 401, 404 (unknown session: post `/v1/session` first),
413, 429 (too many sessions) or 500.

## Versioning

`protocol` is a single integer. It only changes when an existing field or action changes meaning. New fields and
action kinds are added without a bump, so clients ignore what they do not know.
