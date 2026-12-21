import assert from 'node:assert/strict'
import { test } from 'node:test'
import { Framer, downsample, rms, toPcm16 } from './audio.js'
import { EnergyVad, Segmenter } from './vad.js'

const frame = (level: number) => new Float32Array(512).fill(level)

function run(levels: number[], opts = {}) {
  const vad = new EnergyVad()
  const seg = new Segmenter(opts)
  const out = []
  for (const l of levels) {
    const f = frame(l)
    const s = seg.feed(f, vad.score(f))
    if (s) out.push(s)
  }
  return out
}

const speech = (n: number) => Array(n).fill(0.1)
const quiet = (n: number) => Array(n).fill(0.001)

test('speech followed by silence becomes one utterance with preroll', () => {
  const [u, ...rest] = run([...quiet(20), ...speech(30), ...quiet(30)])
  assert.equal(rest.length, 0)
  assert.ok(u)
  assert.equal(u.speechFrames, 9 + 30) // 300 ms of preroll (9 frames) plus the speech
  assert.ok(u.trailingSilenceFrames >= 22) // about 700 ms of quiet closed it
})

test('a short blip is dropped', () => {
  assert.equal(run([...quiet(20), ...speech(4), ...quiet(30)]).length, 0)
})

test('a pause shorter than the end silence stays in one utterance', () => {
  assert.equal(run([...speech(20), ...quiet(10), ...speech(20), ...quiet(30)]).length, 1)
})

test('two sentences with a long pause are two utterances', () => {
  assert.equal(run([...speech(20), ...quiet(30), ...speech(20), ...quiet(30)]).length, 2)
})

test('a very long utterance is cut at the maximum', () => {
  const out = run(speech(400), { maxUtteranceMs: 2000 })
  assert.ok(out.length >= 5)
})

test('the noise floor follows a noisy room', () => {
  const vad = new EnergyVad()
  const before = vad.startRms
  for (let i = 0; i < 400; i++) vad.score(frame(0.01)) // steady hiss below the start threshold
  assert.ok(vad.startRms > before)
  assert.ok(vad.score(frame(0.01)) < 0.5) // the hiss is not speech
  assert.ok(vad.score(frame(0.2)) > 0.5)
})

test('downsample, pcm conversion, rms and framing', () => {
  const ten = Float32Array.from({ length: 48 }, (_, i) => (i % 3 === 0 ? 1 : 0))
  const down = downsample(ten, 48000, 16000)
  assert.equal(down.length, 16)
  assert.ok(Math.abs(down[0]! - 1 / 3) < 1e-6)
  assert.throws(() => downsample(down, 8000, 16000))
  assert.deepEqual([...toPcm16(Float32Array.from([0, 1, -1, 2]))], [0, 32767, -32768, 32767])
  assert.ok(Math.abs(rms(frame(0.5)) - 0.5) < 1e-6)
  const framer = new Framer(512)
  assert.equal(framer.push(new Float32Array(300)).length, 0)
  assert.equal(framer.push(new Float32Array(800)).length, 2)
  assert.equal(framer.push(new Float32Array(100)).length, 0)
  assert.equal(framer.push(new Float32Array(336)).length, 1)
})
