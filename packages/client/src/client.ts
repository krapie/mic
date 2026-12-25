import type { Action, Capability, ControlCommand, Reply, SessionInfo, Utterance } from './protocol.js'

export interface MicClientOptions {
  /** Where the service (or your server's proxy of it) lives, for example "/api/assistant/mic". */
  baseUrl: string
  /** A stable id for this person and device; the service keeps the pause tuning under it. */
  session: string
  /** Called for every batch of actions, in order. Apply them to your UI here. */
  onActions: (actions: Action[], reply: Reply) => void
  /** Headers for every request, such as an Authorization token. May be async. */
  headers?: () => Record<string, string> | Promise<Record<string, string>>
  capabilities?: Capability[]
  /** Words from the page (names, projects) that help the speech recognizer. */
  vocab?: () => string[]
  /** True while the person is talking: the automatic send waits until they stop. */
  busy?: () => boolean
  onError?: (error: Error) => void
  /** Called with the number of utterances being transcribed. */
  onInflight?: (n: number) => void
  fetch?: typeof fetch
  now?: () => number
  setTimer?: (fn: () => void, ms: number) => unknown
  clearTimer?: (id: unknown) => void
}

export class MicHttpError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

/**
 * Posts utterances to the service in order, hands the actions back, and fires the automatic send when the
 * service says the wait is over. It owns no audio: feed it finished utterances.
 */
export class MicClient {
  private fetchFn: typeof fetch
  private now: () => number
  private setTimer: (fn: () => void, ms: number) => unknown
  private clearTimer: (id: unknown) => void
  private chain: Promise<unknown> = Promise.resolve()
  private inflight = 0
  private timer: unknown = null
  private disposed = false
  info: SessionInfo | null = null

  constructor(private o: MicClientOptions) {
    this.fetchFn = o.fetch ?? ((...a) => fetch(...a))
    this.now = o.now ?? (() => Date.now())
    this.setTimer = o.setTimer ?? ((fn, ms) => setTimeout(fn, ms))
    this.clearTimer = o.clearTimer ?? ((id) => clearTimeout(id as ReturnType<typeof setTimeout>))
  }

  private async call<T>(path: string, init: { json?: unknown; body?: BodyInit; headers?: Record<string, string> }): Promise<T> {
    const headers = { ...(await this.o.headers?.()), ...init.headers }
    if (init.json !== undefined) headers['Content-Type'] = 'application/json'
    const res = await this.fetchFn(`${this.o.baseUrl}${path}`, {
      method: 'POST',
      headers,
      body: init.json !== undefined ? JSON.stringify(init.json) : init.body,
    })
    if (!res.ok) {
      let message = res.statusText
      try {
        message = ((await res.json()) as { error?: string }).error ?? message
      } catch {
        /* not JSON */
      }
      throw new MicHttpError(res.status, message)
    }
    return (await res.json()) as T
  }

  /** Start (or resume) the session. Call once before sending utterances. */
  async open(): Promise<SessionInfo> {
    this.info = await this.call<SessionInfo>('/session', {
      json: { session: this.o.session, capabilities: this.o.capabilities, vocab: this.o.vocab?.() ?? [] },
    })
    return this.info
  }

  /** Queue an utterance. Utterances are posted one at a time, in the order they were spoken. */
  send(u: Utterance): Promise<Reply | undefined> {
    this.inflight++
    this.o.onInflight?.(this.inflight)
    this.cancelTimer() // a new sentence is being transcribed: do not send before it is read
    const run = this.chain.then(async () => {
      if (this.disposed) return undefined
      const pcm = new Uint8Array(u.pcm.buffer, u.pcm.byteOffset, u.pcm.byteLength)
      const post = () =>
        this.call<Reply>('/utterance', {
          body: pcm as unknown as BodyInit,
          headers: {
            'Content-Type': 'application/octet-stream',
            'X-Mic-Session': this.o.session,
            'X-Mic-Duration-Ms': String(Math.round(u.durationMs)),
            'X-Mic-Ended-Ago-Ms': String(Math.max(0, Math.round(this.now() - u.endedAtMs))),
          },
        })
      return this.apply(
        await post().catch(async (e: unknown) => {
          // The service restarted and forgot the session: open it again and send the sentence once more.
          if (!(e instanceof MicHttpError && e.status === 404) || this.disposed) throw e
          await this.open()
          return post()
        }),
      )
    })
    const done = run.catch((e: unknown) => {
      this.o.onError?.(e instanceof Error ? e : new Error(String(e)))
      return undefined
    })
    this.chain = done.finally(() => {
      this.inflight--
      this.o.onInflight?.(this.inflight)
      if (this.inflight === 0) this.arm(this.last?.send_in_s ?? null)
    })
    return done
  }

  private last: Reply | null = null

  private apply(reply: Reply): Reply {
    this.last = reply
    if (reply.actions.length) this.o.onActions(reply.actions, reply)
    return reply
  }

  /** Send now, discard, or force stop: the buttons next to the microphone. */
  async control(command: ControlCommand): Promise<Reply | undefined> {
    this.cancelTimer()
    try {
      const reply = this.apply(await this.call<Reply>('/control', { json: { session: this.o.session, command } }))
      this.arm(reply.send_in_s)
      return reply
    } catch (e) {
      this.o.onError?.(e instanceof Error ? e : new Error(String(e)))
      return undefined
    }
  }

  private arm(sendInS: number | null): void {
    this.cancelTimer()
    if (sendInS == null || this.disposed) return
    this.timer = this.setTimer(() => void this.tick(), Math.max(0, sendInS * 1000) + 60)
  }

  private async tick(): Promise<void> {
    this.timer = null
    if (this.disposed) return
    if (this.inflight > 0) return // the next reply arms the timer again
    if (this.o.busy?.()) return this.arm(0.3) // still talking: look again shortly
    try {
      const reply = this.apply(await this.call<Reply>('/tick', { json: { session: this.o.session } }))
      this.arm(reply.send_in_s)
    } catch (e) {
      this.o.onError?.(e instanceof Error ? e : new Error(String(e)))
    }
  }

  cancelTimer(): void {
    if (this.timer != null) this.clearTimer(this.timer)
    this.timer = null
  }

  /** Forget what is waiting on this side (the prompt was changed by hand, for instance). */
  reset(): void {
    this.cancelTimer()
    this.last = null
  }

  dispose(): void {
    this.disposed = true
    this.cancelTimer()
  }
}
