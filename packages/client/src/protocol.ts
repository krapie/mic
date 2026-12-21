/** The wire format of `mic serve`. See docs/protocol.md in the mic repository. */
export const PROTOCOL = 1

/** What the service asks the client to do. Unknown kinds must be ignored: newer services add more. */
export type ActionKind =
  | 'wake' // the wake phrase was heard (informational)
  | 'type' // append `text` to the prompt
  | 'submit' // send the prompt (`text` is "auto" for the automatic send after a pause)
  | 'clear' // empty the prompt
  | 'undo' // replace the prompt with `text` (everything but the last sentence)
  | 'interrupt' // stop the agent that is answering
  | 'approval' // `text` is "approve", "always" or "deny" for the pending permission request
  | 'command' // `text` is next_session, previous_session, new_session or goto_session:<n>
  | 'mute'
  | 'unmute'

export interface Action {
  kind: ActionKind | (string & {})
  text: string
}

/** What this client can do. Phrases for the rest stay plain text instead of becoming commands. */
export type Capability =
  | 'interrupt'
  | 'undo'
  | 'approval'
  | 'goto_session'
  | 'next_session'
  | 'previous_session'
  | 'new_session'
  | 'next_window'
  | 'next_mode'

export interface SessionInfo {
  protocol: number
  session: string
  auto_send_s: number
  wake_required: boolean
  wake: string[]
}

export interface Reply {
  actions: Action[]
  /** Seconds until waiting text is sent by itself, or null when nothing is waiting. */
  send_in_s: number | null
  auto_send_s: number
  /** What was heard (utterance replies only). */
  text?: string
  stt_s?: number
  ignored?: string
}

export type ControlCommand = 'send' | 'cancel' | 'forcestop'

/** One finished stretch of speech: 16 kHz mono PCM. */
export interface Utterance {
  pcm: Int16Array
  durationMs: number
  /** When the speech ended (same clock as `now()` of the client), before the closing silence. */
  endedAtMs: number
}

export type MicState = 'off' | 'idle' | 'hearing' | 'transcribing' | 'muted'
