import { FRAME_SAMPLES, SAMPLE_RATE, rms } from './audio.js'

export const FRAME_MS = (FRAME_SAMPLES * 1000) / SAMPLE_RATE

/**
 * A speech score per frame from loudness alone, with a noise floor that follows the room. It is simple
 * on purpose: any better detector (a Silero model, for instance) can replace it, because the Segmenter
 * only needs a number between 0 and 1.
 */
export class EnergyVad {
  private floor = 0.004
  constructor(private minStart = 0.012, private minRelease = 0.007) {}

  get startRms(): number {
    return Math.max(this.minStart, this.floor * 3)
  }

  get releaseRms(): number {
    return Math.max(this.minRelease, this.floor * 2)
  }

  score(frame: Float32Array): number {
    const level = rms(frame)
    let score = 0.1
    if (level >= this.startRms) {
      score = 0.9
    } else {
      if (level >= this.releaseRms) score = 0.4
      this.floor = Math.min(0.05, this.floor * 0.98 + level * 0.02) // not speech: learn the room
    }
    return score
  }
}

export interface SegmenterOptions {
  threshold?: number
  release?: number
  endSilenceMs?: number
  minSpeechMs?: number
  prerollMs?: number
  maxUtteranceMs?: number
}

export interface Segment {
  frames: Float32Array[]
  /** Frames of speech, without the closing silence. */
  speechFrames: number
  /** Silence that had passed when the segment was closed, so the caller can tell when the speech ended. */
  trailingSilenceFrames: number
}

/** The same logic as the desktop daemon's segmenter: frames and their speech score in, utterances out. */
export class Segmenter {
  private threshold: number
  private release: number
  private endFrames: number
  private minSpeechFrames: number
  private maxFrames: number
  private prerollFrames: number
  private preroll: Float32Array[] = []
  private buf: Float32Array[] = []
  private inSpeechNow = false
  private silence = 0
  private speech = 0
  private lastSpeechAt = 0

  constructor(o: SegmenterOptions = {}) {
    this.threshold = o.threshold ?? 0.5
    this.release = o.release ?? 0.35
    this.endFrames = Math.max(1, Math.round((o.endSilenceMs ?? 700) / FRAME_MS))
    this.minSpeechFrames = Math.max(1, Math.round((o.minSpeechMs ?? 300) / FRAME_MS))
    this.maxFrames = Math.round((o.maxUtteranceMs ?? 30000) / FRAME_MS)
    this.prerollFrames = Math.max(1, Math.round((o.prerollMs ?? 300) / FRAME_MS))
  }

  get inSpeech(): boolean {
    return this.inSpeechNow
  }

  feed(frame: Float32Array, score: number): Segment | null {
    if (!this.inSpeechNow) {
      if (score >= this.threshold) {
        this.inSpeechNow = true
        this.buf = [...this.preroll, frame]
        this.preroll = []
        this.speech = 1
        this.silence = 0
        this.lastSpeechAt = this.buf.length
      } else {
        this.preroll.push(frame)
        if (this.preroll.length > this.prerollFrames) this.preroll.shift()
      }
      return null
    }
    this.buf.push(frame)
    if (score >= this.release) {
      this.silence = 0
      this.lastSpeechAt = this.buf.length
      if (score >= this.threshold) this.speech++
    } else {
      this.silence++
    }
    if (this.silence >= this.endFrames || this.buf.length >= this.maxFrames) return this.finish()
    return null
  }

  flush(): Segment | null {
    return this.inSpeechNow ? this.finish() : null
  }

  private finish(): Segment | null {
    const ok = this.speech >= this.minSpeechFrames
    const frames = this.buf.slice(0, this.lastSpeechAt + Math.min(this.silence, 3)) // keep a short tail
    const speechFrames = this.lastSpeechAt
    const trailingSilenceFrames = this.buf.length - this.lastSpeechAt
    this.buf = []
    this.inSpeechNow = false
    this.silence = 0
    this.speech = 0
    return ok ? { frames, speechFrames, trailingSilenceFrames } : null
  }
}

export function concat(frames: Float32Array[]): Float32Array {
  const out = new Float32Array(frames.reduce((n, f) => n + f.length, 0))
  let at = 0
  for (const f of frames) {
    out.set(f, at)
    at += f.length
  }
  return out
}
