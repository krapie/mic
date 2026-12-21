# Security Policy

mic is local by default: speech is transcribed on your Mac and audio is not stored. `mic serve` is an opt-in HTTP
service you run yourself (token required on a network address, audio held in memory for one request). The
security surface is what it can do on your machine:

- It listens to the microphone continuously.
- In paste mode it has Accessibility permission, types into the frontmost allowed app and presses Enter.
- Transcripts are written to the log unless `ui.log_transcripts = false`.
- Anyone within earshot who says the wake phrase can dictate into Claude Code. Mute it when you are
  not the only speaker.
- The Whisper model is downloaded from Hugging Face on first run.

## Reporting a vulnerability

Please report privately through
[GitHub Security Advisories](https://github.com/krapie/mic/security/advisories/new), not in a public
issue. Include what you found, how to reproduce it and the impact.

## Supported versions

mic is at an early `0.x` stage. Only the latest release is supported.
