# @krapie/mic-client

The browser side of [mic](https://github.com/krapie/mic): microphone capture, sentence detection and the HTTP
client for a `mic serve` service, with an optional React hook. It has no runtime dependencies.

```ts
import { MicPipeline } from '@krapie/mic-client'

const mic = new MicPipeline({
  baseUrl: '/api/mic',                 // your server, which forwards to `mic serve` (see docs/serve.md)
  session: 'my-laptop',                // stable per device
  capabilities: ['approval', 'undo', 'interrupt'],
  headers: () => ({ Authorization: `Bearer ${token}` }),
  onActions: (actions) => {            // apply them to your UI
    for (const a of actions) if (a.kind === 'type') composer.append(a.text)
  },
  onState: (s) => console.log(s),      // off | idle | hearing | transcribing | muted
})
await mic.start()                      // from a click: browsers require a gesture
```

With React:

```tsx
import { useMic } from '@krapie/mic-client/react'

const { state, level, start, stop, toggleMute, error } = useMic(() => ({ baseUrl, session, onActions, headers }))
```

What it does for you:

- Captures the microphone (echo cancellation and noise suppression on), resamples to 16 kHz.
- Cuts speech into sentences with a small energy detector that follows the room's noise (swap in a better one: the
  `Segmenter` only needs a number from 0 to 1 per 32 ms frame).
- Posts each sentence in order, applies the actions the service returns, and fires the automatic send when the
  service says the wait is over (waiting while you are still talking).
- Mutes by dropping audio, not queueing it. `stop()` releases the microphone.

The wire format is in [docs/protocol.md](../../docs/protocol.md). Audio goes to the URL you give and nowhere else:
point it at a service you run.

## Develop

```bash
npm install
npm test        # compiles and runs the tests
```

Releases: push a tag `client-v<version>` that matches `package.json`; `.github/workflows/client-release.yml`
publishes to npm with provenance (add the repository as a trusted publisher on npmjs.com first).
