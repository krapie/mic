export const SAMPLE_RATE = 16000
export const FRAME_SAMPLES = 512 // 32 ms at 16 kHz, like the desktop daemon

/** Average-pool a buffer down to 16 kHz (or any lower rate). Good enough for speech recognition. */
export function downsample(input: Float32Array, inRate: number, outRate = SAMPLE_RATE): Float32Array {
  if (inRate === outRate) return input
  if (inRate < outRate) throw new Error(`cannot upsample ${inRate} to ${outRate}`)
  const ratio = inRate / outRate
  const out = new Float32Array(Math.floor(input.length / ratio))
  for (let i = 0; i < out.length; i++) {
    const from = Math.floor(i * ratio)
    const to = Math.min(input.length, Math.floor((i + 1) * ratio))
    let sum = 0
    for (let j = from; j < to; j++) sum += input[j]!
    out[i] = sum / Math.max(1, to - from)
  }
  return out
}

export function toPcm16(input: Float32Array): Int16Array {
  const out = new Int16Array(input.length)
  for (let i = 0; i < input.length; i++) {
    const v = Math.max(-1, Math.min(1, input[i]!))
    out[i] = v < 0 ? v * 0x8000 : v * 0x7fff
  }
  return out
}

export function rms(frame: Float32Array): number {
  if (frame.length === 0) return 0
  let sum = 0
  for (let i = 0; i < frame.length; i++) sum += frame[i]! * frame[i]!
  return Math.sqrt(sum / frame.length)
}

/** Collects arbitrary-sized buffers and hands out exact frames. */
export class Framer {
  private rest = new Float32Array(0)
  constructor(private size = FRAME_SAMPLES) {}

  push(input: Float32Array): Float32Array[] {
    const all = new Float32Array(this.rest.length + input.length)
    all.set(this.rest)
    all.set(input, this.rest.length)
    const frames: Float32Array[] = []
    let at = 0
    while (all.length - at >= this.size) {
      frames.push(all.slice(at, at + this.size))
      at += this.size
    }
    this.rest = all.slice(at)
    return frames
  }
}
