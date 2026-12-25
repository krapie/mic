import { FRAME_SAMPLES, SAMPLE_RATE, toPcm16 } from './audio.js'
import { MicClient, type MicClientOptions } from './client.js'
import { MicCapture } from './capture.js'
import type { MicState } from './protocol.js'
import { EnergyVad, FRAME_MS, Segmenter, type SegmenterOptions, concat } from './vad.js'

export interface PipelineOptions extends Omit<MicClientOptions, 'busy' | 'onInflight'> {
  segmenter?: SegmenterOptions
  deviceId?: string
  onState?: (state: MicState) => void
  /** 0..1 loudness of the latest frame, for a level meter. */
  onLevel?: (level: number) => void
}

/** Microphone, utterance detection and client together. Frames can also be pushed by hand (tests, files). */
export class MicPipeline {
  readonly client: MicClient
  private vad = new EnergyVad()
  private seg: Segmenter
  private capture: MicCapture | null = null
  private muted = false
  private inflight = 0
  private state: MicState = 'off'
  private active = false
  private stopped = false
  private now: () => number

  constructor(private o: PipelineOptions) {
    this.now = o.now ?? (() => Date.now())
    this.seg = new Segmenter(o.segmenter)
    this.client = new MicClient({
      ...o,
      busy: () => this.seg.inSpeech,
      onInflight: (n) => {
        this.inflight = n
        this.publish()
      },
    })
  }

  private publish(): void {
    if (!this.active) return
    const next: MicState = this.muted ? 'muted' : this.seg.inSpeech ? 'hearing' : this.inflight > 0 ? 'transcribing' : 'idle'
    if (next !== this.state) {
      this.state = next
      this.o.onState?.(next)
    }
  }

  /** Ask for the microphone and start. Call from a click. */
  async start(): Promise<void> {
    await this.client.open()
    if (this.stopped) return
    const capture = await MicCapture.start({ deviceId: this.o.deviceId, onFrame: (f) => this.pushFrame(f) })
    // stop() can run while the service or the permission prompt is awaited: do not leave the microphone on after it.
    if (this.stopped) return capture.stop()
    this.capture = capture
    this.muted = false
    this.active = true
    this.state = 'idle'
    this.o.onState?.('idle')
  }

  /** One 32 ms frame of 16 kHz audio. */
  pushFrame(frame: Float32Array): void {
    if (this.muted || frame.length !== FRAME_SAMPLES) return
    if (!this.active) {
      this.active = true // frames pushed by hand (a file, a test): no capture to start
      this.state = 'idle'
    }
    let level = 0
    for (let i = 0; i < frame.length; i++) level += frame[i]! * frame[i]!
    this.o.onLevel?.(Math.min(1, Math.sqrt(level / frame.length) * 8))
    const seg = this.seg.feed(frame, this.vad.score(frame))
    if (seg) {
      const pcm = toPcm16(concat(seg.frames))
      this.client.send({
        pcm,
        durationMs: (seg.speechFrames * FRAME_SAMPLES * 1000) / SAMPLE_RATE,
        endedAtMs: this.now() - seg.trailingSilenceFrames * FRAME_MS,
      })
    }
    this.publish()
  }

  /** Stop listening but keep the session: audio is dropped, not queued. */
  mute(): void {
    this.muted = true
    this.seg.flush()
    this.publish()
  }

  unmute(): void {
    this.muted = false
    this.publish()
  }

  /** Release the microphone and end the session on this side. Final: make a new pipeline to start again. */
  stop(): void {
    this.stopped = true
    this.capture?.stop()
    this.capture = null
    this.client.dispose()
    this.seg.flush()
    this.active = false
    this.state = 'off'
    this.o.onState?.('off')
  }
}
