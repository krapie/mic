import { FRAME_SAMPLES, Framer, SAMPLE_RATE, downsample } from './audio.js'

// Runs on the audio thread: forwards each 128-sample block of the first channel.
const WORKLET = `
class MicTap extends AudioWorkletProcessor {
  process(inputs) {
    const ch = inputs[0] && inputs[0][0]
    if (ch && ch.length) this.port.postMessage(ch.slice(0))
    return true
  }
}
registerProcessor('mic-tap', MicTap)
`

export interface CaptureOptions {
  /** Called with 32 ms frames of 16 kHz mono audio in the range -1..1. */
  onFrame: (frame: Float32Array) => void
  deviceId?: string
}

/** The browser microphone as a stream of 16 kHz frames. Start it from a click: browsers require a gesture. */
export class MicCapture {
  private constructor(
    private stream: MediaStream,
    private ctx: AudioContext,
    private node: AudioWorkletNode,
  ) {}

  static async start(o: CaptureOptions): Promise<MicCapture> {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('This browser cannot use the microphone here (it needs HTTPS).')
    }
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        deviceId: o.deviceId ? { exact: o.deviceId } : undefined,
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    })
    try {
      const ctx = new AudioContext({ sampleRate: SAMPLE_RATE }) // iOS Safari may ignore it: we resample anyway
      if (!ctx.audioWorklet) throw new Error('This browser has no AudioWorklet.')
      const url = URL.createObjectURL(new Blob([WORKLET], { type: 'text/javascript' }))
      try {
        await ctx.audioWorklet.addModule(url)
      } finally {
        URL.revokeObjectURL(url)
      }
      if (ctx.state === 'suspended') await ctx.resume()
      const node = new AudioWorkletNode(ctx, 'mic-tap', { numberOfOutputs: 0 })
      const framer = new Framer(FRAME_SAMPLES)
      node.port.onmessage = (e: MessageEvent<Float32Array>) => {
        for (const frame of framer.push(downsample(e.data, ctx.sampleRate))) o.onFrame(frame)
      }
      ctx.createMediaStreamSource(stream).connect(node)
      return new MicCapture(stream, ctx, node)
    } catch (e) {
      stream.getTracks().forEach((t) => t.stop())
      throw e
    }
  }

  /** Release the microphone: the browser's recording indicator goes off. */
  stop(): void {
    this.node.port.onmessage = null
    this.node.disconnect()
    this.stream.getTracks().forEach((t) => t.stop())
    void this.ctx.close()
  }
}
