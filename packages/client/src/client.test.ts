import assert from 'node:assert/strict'
import { test } from 'node:test'
import { MicClient } from './client.js'
import type { Action, Reply, Utterance } from './protocol.js'

type Call = { path: string; body: unknown; headers: Record<string, string> }

function harness(replies: Record<string, Reply[] | Reply>, opts: { busy?: () => boolean } = {}) {
  const calls: Call[] = []
  const applied: Action[][] = []
  const timers: { fn: () => void; ms: number; id: number; live: boolean }[] = []
  let clock = 10_000
  const fetchFn = (async (url: string, init: RequestInit) => {
    const path = String(url).replace('/mic', '')
    calls.push({ path, body: init.body, headers: init.headers as Record<string, string> })
    const r = replies[path]
    const reply = Array.isArray(r) ? r.shift() : r
    if (!reply) return new Response(JSON.stringify({ error: 'nope' }), { status: 500 })
    return new Response(JSON.stringify(reply), { status: 200 })
  }) as typeof fetch
  const errors: Error[] = []
  const client = new MicClient({
    baseUrl: '/mic',
    session: 'web',
    onActions: (a) => applied.push(a),
    onError: (e) => errors.push(e),
    headers: () => ({ Authorization: 'Bearer t' }),
    fetch: fetchFn,
    now: () => clock,
    setTimer: (fn, ms) => {
      const t = { fn: () => { t.live = false; fn() }, ms, id: timers.length, live: true }
      timers.push(t)
      return t.id
    },
    clearTimer: (id) => {
      const t = timers[id as number]
      if (t) t.live = false
    },
    busy: opts.busy,
  })
  const live = () => timers.filter((t) => t.live)
  return { client, calls, applied, timers, live, errors, advance: (ms: number) => (clock += ms) }
}

const utt = (endedAtMs = 9_300): Utterance => ({ pcm: new Int16Array([1, 2, 3, 4]), durationMs: 1000, endedAtMs })
const reply = (over: Partial<Reply> = {}): Reply => ({ actions: [], send_in_s: null, auto_send_s: 3, ...over })

test('open posts the session with capabilities and vocabulary', async () => {
  const h = harness({ '/session': { protocol: 1, session: 'web' } as never })
  ;(h.client as unknown as { o: { capabilities: string[]; vocab: () => string[] } }).o.capabilities = ['approval']
  ;(h.client as unknown as { o: { vocab: () => string[] } }).o.vocab = () => ['billing']
  await h.client.open()
  assert.equal(h.calls[0]!.path, '/session')
  assert.deepEqual(JSON.parse(h.calls[0]!.body as string), { session: 'web', capabilities: ['approval'], vocab: ['billing'] })
  assert.equal(h.calls[0]!.headers.Authorization, 'Bearer t')
})

test('an utterance is posted as raw PCM with timing headers and its actions are applied', async () => {
  const h = harness({ '/utterance': reply({ actions: [{ kind: 'type', text: 'hello' }], send_in_s: 3 }) })
  const r = await h.client.send(utt())
  assert.equal(r?.actions[0]?.text, 'hello')
  const c = h.calls[0]!
  assert.equal(c.headers['X-Mic-Session'], 'web')
  assert.equal(c.headers['X-Mic-Duration-Ms'], '1000')
  assert.equal(c.headers['X-Mic-Ended-Ago-Ms'], '700') // now 10_000, speech ended at 9_300
  assert.equal(c.headers['Content-Type'], 'application/octet-stream')
  assert.equal((c.body as Uint8Array).byteLength, 8)
  assert.deepEqual(h.applied, [[{ kind: 'type', text: 'hello' }]])
})

test('the automatic send is armed from send_in_s and calls tick', async () => {
  const h = harness({
    '/utterance': reply({ actions: [{ kind: 'type', text: 'x' }], send_in_s: 2 }),
    '/tick': reply({ actions: [{ kind: 'submit', text: 'auto' }], send_in_s: null }),
  })
  await h.client.send(utt())
  await new Promise((r) => setImmediate(r))
  const [t] = h.live()
  assert.ok(t)
  assert.equal(t.ms, 2060)
  t.fn()
  await new Promise((r) => setImmediate(r))
  assert.equal(h.calls.at(-1)!.path, '/tick')
  assert.deepEqual(h.applied.at(-1), [{ kind: 'submit', text: 'auto' }])
  assert.equal(h.live().length, 0)
})

test('a new utterance cancels the pending send until its reply arrives', async () => {
  const h = harness({
    '/utterance': [reply({ send_in_s: 2 }), reply({ send_in_s: 3 })],
  })
  await h.client.send(utt())
  await new Promise((r) => setImmediate(r))
  assert.equal(h.live().length, 1)
  const second = h.client.send(utt())
  assert.equal(h.live().length, 0) // cancelled the moment speech was sent
  await second
  await new Promise((r) => setImmediate(r))
  assert.equal(h.live().length, 1)
  assert.equal(h.live()[0]!.ms, 3060)
})

test('utterances are posted one at a time, in order', async () => {
  const order: string[] = []
  const h = harness({ '/utterance': reply() })
  let release!: () => void
  const gate = new Promise<void>((r) => (release = r))
  const real = (h.client as unknown as { fetchFn: typeof fetch }).fetchFn
  ;(h.client as unknown as { fetchFn: typeof fetch }).fetchFn = (async (...a: Parameters<typeof fetch>) => {
    order.push(`start ${(a[1]!.headers as Record<string, string>)['X-Mic-Duration-Ms']}`)
    if (order.length === 1) await gate
    const res = await real(...a)
    order.push('end')
    return res
  }) as typeof fetch
  const a = h.client.send({ ...utt(), durationMs: 111 })
  const b = h.client.send({ ...utt(), durationMs: 222 })
  await new Promise((r) => setImmediate(r))
  assert.deepEqual(order, ['start 111'])
  release()
  await Promise.all([a, b])
  assert.deepEqual(order, ['start 111', 'end', 'start 222', 'end'])
})

test('tick waits while the person is still talking', async () => {
  let talking = true
  const h = harness({ '/utterance': reply({ send_in_s: 1 }), '/tick': reply() }, { busy: () => talking })
  await h.client.send(utt())
  await new Promise((r) => setImmediate(r))
  h.live()[0]!.fn()
  await new Promise((r) => setImmediate(r))
  assert.equal(h.calls.filter((c) => c.path === '/tick').length, 0)
  assert.equal(h.live()[0]!.ms, 360) // looks again shortly
  talking = false
  h.live()[0]!.fn()
  await new Promise((r) => setImmediate(r))
  assert.equal(h.calls.filter((c) => c.path === '/tick').length, 1)
})

test('errors are reported and do not stop later utterances', async () => {
  const h = harness({ '/utterance': [undefined as never, reply({ actions: [{ kind: 'type', text: 'ok' }] })] })
  await h.client.send(utt())
  assert.equal(h.errors.length, 1)
  await h.client.send(utt())
  assert.deepEqual(h.applied.at(-1), [{ kind: 'type', text: 'ok' }])
})

test('control re-arms the timer from the reply, and dispose stops everything', async () => {
  const h = harness({ '/control': reply({ actions: [{ kind: 'clear', text: '' }], send_in_s: null }) })
  await h.client.control('cancel')
  assert.deepEqual(h.applied, [[{ kind: 'clear', text: '' }]])
  assert.equal(h.live().length, 0)
  h.client.dispose()
  assert.equal(await h.client.send(utt()), undefined)
})

test('a restarted service that forgot the session gets it again, once', async () => {
  const paths: string[] = []
  let known = false
  const got: string[] = []
  const errors: string[] = []
  const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
  const c = new MicClient({
    baseUrl: '/mic',
    session: 'web',
    onActions: (a) => got.push(...a.map((x) => x.text)),
    onError: (e) => errors.push(e.message),
    fetch: (async (url: string) => {
      paths.push(url)
      if (url.endsWith('/session')) return (known = true), reply({})
      return known ? reply({ actions: [{ kind: 'type', text: 'hi' }], send_in_s: null, auto_send_s: 3 }) : reply({ error: 'unknown session' }, 404)
    }) as typeof fetch,
  })
  await c.send({ pcm: new Int16Array(4), durationMs: 1, endedAtMs: 0 })
  assert.deepEqual(paths, ['/mic/utterance', '/mic/session', '/mic/utterance'])
  assert.deepEqual([got, errors], [['hi'], []])
})
