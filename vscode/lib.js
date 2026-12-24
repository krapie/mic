'use strict';
// Pure helpers, kept free of the vscode module so `node --test` can run them.

const PREFIX = '@@mic ';

/** Parse one daemon stdout line. Returns the event object, or null for plain log lines. */
function parseLine(line) {
  if (!line.startsWith(PREFIX)) return null;
  try {
    const obj = JSON.parse(line.slice(PREFIX.length));
    return obj && typeof obj.event === 'string' ? obj : null;
  } catch {
    return null;
  }
}

/** Split a streamed chunk into complete lines, keeping the unfinished tail. */
function splitLines(buffer, chunk) {
  const parts = (buffer + chunk).split('\n');
  const rest = parts.pop();
  return { lines: parts.map((l) => l.replace(/\r$/, '')), rest };
}

/** What Claude Code is waiting for, shown over the idle states. Set from the hook marker files. */
function attention(s) {
  if (s.approval) {
    return {
      text: '$(bell) approval needed',
      tooltip: 'Claude Code is asking for permission. Say "Hey Claude, approve" (or "always allow", "deny").',
      warn: true, tone: 'attention',
    };
  }
  if (s.done) return { text: '$(check) Claude finished', tooltip: 'Claude Code is done and waiting for you.', warn: false, tone: 'done' };
  return null;
}

const INPUT_PROBLEM = {
  silent: {
    text: '$(warning) mic: only silence',
    tooltip:
      'The microphone sends only silence. Check System Settings, Privacy & Security, Microphone for VS Code, ' +
      'and the input device in Sound settings.',
  },
  no_audio: {
    text: '$(warning) mic: no input',
    tooltip: 'No audio arrives from the microphone. Was the device unplugged or switched? Stop and start mic to reopen it.',
  },
};

const IGNORED = {
  text: '$(eye-closed) mic: ignored',
  tooltip: 'You spoke while VS Code was not the focused window, so nothing was typed. mic only types into a focused VS Code window.',
  warn: false, tone: 'ignored',
};

/** Problems and notices that apply to the daemon wherever it runs. */
function notice(s) {
  if (s.input && s.input.ok === false) return { ...(INPUT_PROBLEM[s.input.reason] || INPUT_PROBLEM.no_audio), warn: true, tone: 'problem' };
  if (s.ignoredRecent) return IGNORED;
  return null;
}

/**
 * Status bar text for a state: { running, ready, muted, soft, pendingLeft (seconds or null), other (the
 * daemon runs in another window), input ({ ok, reason }), ignoredRecent }.
 */
function statusFor(s) {
  if (s.other && !s.phase) {
    const a = attention(s);
    if (a) return a;
    const n = notice(s);
    if (n) return n;
    if (s.muted) {
      return {
        text: '$(mute) mic muted (shared)',
        tooltip: 'The daemon runs in another window and its microphone is off. Click to turn it on.',
        warn: true, tone: 'muted',
      };
    }
    return {
      text: '$(mic) mic (shared)',
      tooltip: 'The daemon runs in another window; speech goes to whichever window is focused. Click to mute or unmute.',
      warn: false, tone: 'shared',
    };
  }
  // A shared window is "running" through the owner's daemon: show its phases, not "mic off".
  if (!s.running && !s.other) return { text: '$(circle-slash) mic off', tooltip: 'mic daemon is not running. Click to start.', warn: false, tone: 'off' };
  if (!s.ready && !s.other) return { text: '$(sync~spin) mic starting', tooltip: 'Loading the speech model...', warn: false, tone: 'starting' };
  if (s.muted) {
    return {
      text: '$(mute) mic muted',
      tooltip: s.soft ? 'Soft mute: say "Hey Claude, mic on" or click to listen again.' : 'Microphone is off. Click to turn it on.',
      warn: true, tone: 'muted',
    };
  }
  if (s.phase === 'hearing') return { text: '$(record) hearing', tooltip: 'Picking up speech.', warn: true, tone: 'hearing' };
  if (s.phase === 'transcribing') {
    return { text: '$(sync~spin) transcribing', tooltip: 'Turning speech into text.', warn: false, tone: 'busy' };
  }
  if (s.pendingLeft != null) {
    return {
      text: `$(clock) sending in ${Math.max(0, Math.ceil(s.pendingLeft))}s`,
      tooltip: 'Click to discard the text before it is sent.',
      warn: true, tone: 'pending',
    };
  }
  if (s.phase === 'heard') return { text: '$(check) heard', tooltip: 'Recognised.', warn: false, tone: 'heard' };
  const a = attention(s);
  if (a) return a;
  const n = notice(s);
  if (n) return n;
  return { text: '$(mic) mic', tooltip: 'Listening for "Hey Claude". Click to mute.', warn: false, tone: 'listening' };
}

/**
 * Colors per tone. The status bar only allows two backgrounds (error, warning), so the rest is the text color.
 * Red background: the microphone is off or broken. Yellow: something waits for you. Colored text otherwise.
 */
const TONES = {
  listening: { color: 'charts.green' },
  shared: { color: 'charts.green' },
  heard: { color: 'charts.green' },
  hearing: { color: 'charts.red' },
  busy: { color: 'charts.blue' },
  starting: { color: 'charts.yellow' },
  ignored: { color: 'charts.orange' },
  done: { color: 'charts.green' },
  off: { color: 'disabledForeground' },
  pending: { background: 'statusBarItem.warningBackground' },
  attention: { background: 'statusBarItem.warningBackground' },
  muted: { background: 'statusBarItem.errorBackground' },
  problem: { background: 'statusBarItem.errorBackground' },
};

/** { background, color } theme color ids for a status, or {} when colors are switched off. */
function colorsFor(status, enabled = true) {
  return (enabled && TONES[status.tone]) || {};
}

/** "12 s ago", "3 min ago", "2 h ago". */
function ago(at, now) {
  const s = Math.max(0, Math.round((now - at) / 1000));
  if (s < 60) return `${s} s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  return `${Math.floor(s / 3600)} h ago`;
}

/**
 * The lines of the status details (tooltip and "mic: Show status"): where the daemon runs, which
 * microphone, whether it listens, the auto-send wait, and when speech was last heard or ignored.
 */
function detailsFor(s, now) {
  const lines = [];
  if (s.other) lines.push(`Daemon: in another window${s.owner ? ` (${s.owner})` : ''}`);
  else if (!s.running) lines.push('Daemon: not running');
  else lines.push(`Daemon: this window${s.startedAt ? `, up ${ago(s.startedAt, now).replace(' ago', '')}` : ''}`);
  if (s.running || s.other) {
    let mic = `Microphone: ${s.device || 'system default'}`;
    if (s.input && s.input.ok === false) mic += s.input.reason === 'silent' ? ' (only silence)' : ' (no input)';
    lines.push(mic);
    lines.push(`Listening: ${s.muted ? (s.soft ? 'paused by voice (say "Hey Claude, mic on")' : 'off (muted)') : 'on'}`);
    if (s.autoSend) lines.push(`Auto-send: ${Number(s.autoSend).toFixed(1)} s after you stop`);
    lines.push(`Last heard: ${s.heardAt ? ago(s.heardAt, now) : 'nothing yet'}`);
    if (s.ignoredAt) lines.push(`Last ignored: ${ago(s.ignoredAt, now)} (VS Code was not focused)`);
    lines.push('Types into: the focused VS Code window');
  }
  return lines;
}

/** Whether there is something Esc should force stop. Otherwise Esc keeps its normal meaning. */
function isBusy(s) {
  return !s.muted && (s.pendingUntil != null || s.phase === 'hearing' || s.phase === 'transcribing');
}

/** What a click on the status bar should do for a state. */
function clickAction(s) {
  if (s.other) return 'toggle';
  if (!s.running) return 'start';
  if (s.pendingLeft != null) return 'cancel';
  return 'toggle';
}

// Handled by this extension (see stepSession), so they can be relayed to the focused window.
const SESSION_COMMANDS = {
  next_session: 'mic.nextSession',
  previous_session: 'mic.previousSession',
  new_session: 'claude-vscode.editor.open', // Open in New Tab
};

/**
 * Which Claude Code tab is `step` places to the right of the current one, wrapping around.
 * groups: [{ viewColumn, isActive, tabs: [{ isClaude, isActive }] }] in editor order.
 * Returns { viewColumn, index } or null when there is no other Claude tab to go to.
 */
function pickTab(groups, step) {
  const claude = [];
  let current = -1;
  for (const group of groups) {
    group.tabs.forEach((tab, index) => {
      if (!tab.isClaude) return;
      // The visible chat of the active group; else any visible chat.
      if (tab.isActive && (group.isActive || current < 0)) current = claude.length;
      claude.push({ viewColumn: group.viewColumn, index });
    });
  }
  if (current < 0) return claude[step > 0 ? 0 : claude.length - 1] || null;
  if (claude.length < 2) return null;
  return claude[(current + step + claude.length) % claude.length];
}

/** The nth Claude Code tab (1 = first, in editor order), or null when there are fewer. Same shape as pickTab. */
function pickTabAt(groups, n) {
  const claude = [];
  for (const group of groups) {
    group.tabs.forEach((tab, index) => {
      if (tab.isClaude) claude.push({ viewColumn: group.viewColumn, index });
    });
  }
  return claude[n - 1] || null;
}

/** Whether a marker file written at `mtimeMs` is still fresh at `now`. A missing file (null) is not. */
function fresh(mtimeMs, now, maxAgeMs) {
  return mtimeMs != null && now - mtimeMs >= 0 && now - mtimeMs < maxAgeMs;
}

/**
 * What a window should write to the shared focus file when its focus changes, or null for "leave it".
 * A blurred window only clears the entry if it still names itself: another window may have claimed it.
 * folder: the window's workspace folder, so the daemon can learn the project's words.
 */
function focusUpdate(current, self, focused, folder) {
  if (focused) return folder ? { window: self, folder } : { window: self };
  return current && current.window === self ? { window: null } : null;
}

/**
 * Folder of the mic daemon project. An explicit setting wins; otherwise an existing install in one of
 * the usual places; otherwise where a new install goes.
 */
function resolveProject(configured, home, hasProject) {
  if (configured) return expandHome(configured, home);
  for (const dir of [`${home}/Downloads/mic`, `${home}/mic`]) {
    if (hasProject(`${dir}/pyproject.toml`)) return dir;
  }
  return `${home}/mic`;
}

/** Expand a leading ~ to the home directory. */
function expandHome(p, home) {
  return p === '~' ? home : p.startsWith('~/') ? home + p.slice(1) : p;
}

module.exports = { colorsFor, TONES, detailsFor, ago, notice, pickTabAt, fresh, attention, pickTab, SESSION_COMMANDS, focusUpdate, PREFIX, parseLine, splitLines, statusFor, clickAction, isBusy, expandHome, resolveProject };
