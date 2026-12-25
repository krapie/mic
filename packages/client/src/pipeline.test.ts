import assert from 'node:assert/strict'
import { test } from 'node:test'
import { MicCapture } from './capture.js'
import { MicPipeline } from './pipeline.js'
import type { MicState } from './protocol.js'

test('frames in, an utterance posted with the right timing, states reported', async () => {
  const posts: { path: string; headers: Record<string, string>; bytes: number }[] = []
  let clock = 0
  const states: MicState[] = []
  const p = new MicPipeline({
    baseUrl: '/mic',
    session: 'web',
    onActions: () => {},
    now: () => clock,
    onState: (s) => states.push(s),
    fetch: (async (url: string, init: RequestInit) => {
      const body = init.body as Uint8Array | undefined
      posts.push({ path: String(url), headers: init.headers as Record<string, string>, bytes: body?.byteLength ?? 0 })
      return new Response(JSON.stringify({ actions: [], send_in_s: null, auto_send_s: 3 }), { status: 200 })
    }) as typeof fetch,
  })
  const loud = new Float32Array(512).fill(0.1)
  const quiet = new Float32Array(512).fill(0.001)
  const push = (f: Float32Array, n: number) => {
    for (let i = 0; i < n; i++) {
      clock += 32
      p.pushFrame(f)
    }
  }
  push(quiet, 10)
  push(loud, 30)
  assert.ok(states.includes('hearing'))
  push(quiet, 22) // the closing silence: the utterance ends on the last of these
  await new Promise((r) => setImmediate(r))
  const utt = posts.find((x) => x.path === '/mic/utterance')
  assert.ok(utt)
  assert.equal(Number(utt.headers['X-Mic-Duration-Ms']) > 900, true)
  const endedAgo = Number(utt.headers['X-Mic-Ended-Ago-Ms'])
  assert.ok(endedAgo >= 650 && endedAgo <= 800, `ended ${endedAgo} ms ago`) // about the closing silence
  assert.ok(utt.bytes > 30 * 512 * 2)
  assert.ok(states.includes('transcribing'))
  assert.equal(states.at(-1), 'idle')
})

test('muted audio is dropped, not queued', async () => {
  const posts: string[] = []
  const p = new MicPipeline({
    baseUrl: '/mic',
    session: 'web',
    onActions: () => {},
    fetch: (async (url: string) => {
      posts.push(String(url))
      return new Response('{}', { status: 200 })
    }) as typeof fetch,
  })
  p.mute()
  const loud = new Float32Array(512).fill(0.1)
  for (let i = 0; i < 80; i++) p.pushFrame(loud)
  await new Promise((r) => setImmediate(r))
  assert.deepEqual(posts, [])
})

test('stop while starting never leaves the microphone on', async (t) => {
  let opened = 0
  let released = 0
  let grant: () => void = () => {}
  t.mock.method(MicCapture, 'start', async () => {
    opened++
    await new Promise<void>((r) => (grant = r))
    return { stop: () => released++ } as unknown as MicCapture
  })
  const states: MicState[] = []
  const make = () =>
    new MicPipeline({
      baseUrl: '/mic',
      session: 'web',
      onActions: () => {},
      onState: (s) => states.push(s),
      fetch: (async () => new Response('{}', { status: 200 })) as typeof fetch,
    })

  const a = make() // stopped while the service answers: the microphone is not asked for
  const startingA = a.start()
  a.stop()
  await startingA
  assert.equal(opened, 0)

  const b = make() // stopped while the permission prompt is open: released as soon as it is granted
  const startingB = b.start()
  await new Promise((r) => setImmediate(r))
  assert.equal(opened, 1)
  b.stop()
  grant()
  await startingB
  assert.equal(released, 1)
  assert.ok(!states.includes('idle'))
})
