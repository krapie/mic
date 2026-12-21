import { useCallback, useEffect, useRef, useState } from 'react'
import { MicPipeline, type PipelineOptions } from './pipeline.js'
import type { MicState } from './protocol.js'

export interface UseMic {
  state: MicState
  error: string | null
  level: number
  start: () => Promise<void>
  stop: () => void
  mute: () => void
  unmute: () => void
  toggleMute: () => void
  pipeline: MicPipeline | null
}

/**
 * The microphone as a hook. `options` is read once per start: call `start()` from a click.
 * The microphone is released when the component unmounts.
 */
export function useMic(options: () => PipelineOptions): UseMic {
  const [state, setState] = useState<MicState>('off')
  const [error, setError] = useState<string | null>(null)
  const [level, setLevel] = useState(0)
  const pipe = useRef<MicPipeline | null>(null)
  const optionsRef = useRef(options)
  optionsRef.current = options

  const stop = useCallback(() => {
    pipe.current?.stop()
    pipe.current = null
    setLevel(0)
  }, [])

  const start = useCallback(async () => {
    if (pipe.current) return
    setError(null)
    const o = optionsRef.current()
    const p = new MicPipeline({
      ...o,
      onState: (s) => {
        setState(s)
        o.onState?.(s)
      },
      onLevel: (l) => {
        setLevel(l)
        o.onLevel?.(l)
      },
      onError: (e) => {
        setError(e.message)
        o.onError?.(e)
      },
    })
    pipe.current = p
    try {
      await p.start()
    } catch (e) {
      pipe.current = null
      p.stop()
      setError(e instanceof Error ? e.message : String(e))
    }
  }, [])

  const mute = useCallback(() => pipe.current?.mute(), [])
  const unmute = useCallback(() => pipe.current?.unmute(), [])
  const toggleMute = useCallback(() => {
    if (state === 'muted') pipe.current?.unmute()
    else pipe.current?.mute()
  }, [state])

  useEffect(() => stop, [stop])
  return { state, error, level, start, stop, mute, unmute, toggleMute, pipeline: pipe.current }
}
