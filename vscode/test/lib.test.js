'use strict';
const test = require('node:test');
const assert = require('node:assert');
const { resolveProject, isBusy, pickTab, SESSION_COMMANDS, focusUpdate, pickTabAt, fresh, parseLine, splitLines, statusFor, clickAction, expandHome } = require('../lib');

test('parseLine reads events and ignores log lines', () => {
  assert.deepStrictEqual(parseLine('@@mic {"event":"state","muted":true}'), { event: 'state', muted: true });
  assert.strictEqual(parseLine('16:48:15 ready. output=PasteInjector'), null);
  assert.strictEqual(parseLine('@@mic not json'), null);
  assert.strictEqual(parseLine('@@mic {"no":"event"}'), null);
});

test('splitLines keeps the unfinished tail across chunks', () => {
  let r = splitLines('', 'a\nb\nc');
  assert.deepStrictEqual(r.lines, ['a', 'b']);
  r = splitLines(r.rest, 'd\r\ne');
  assert.deepStrictEqual(r.lines, ['cd']);
  assert.strictEqual(r.rest, 'e');
});

test('statusFor covers each state', () => {
  assert.match(statusFor({ running: false }).text, /mic off/);
  assert.match(statusFor({ running: true, ready: false }).text, /starting/);
  assert.match(statusFor({ running: true, ready: true, muted: true }).text, /muted/);
  assert.match(statusFor({ running: true, ready: true, muted: true, soft: true }).tooltip, /mic on/);
  assert.match(statusFor({ running: true, ready: true, pendingLeft: 2.2 }).text, /sending in 3s/);
  assert.strictEqual(statusFor({ running: true, ready: true }).text, '$(mic) mic');
});

test('statusFor shows another window owns the daemon', () => {
  assert.match(statusFor({ running: false, other: true }).text, /shared/);
  assert.strictEqual(clickAction({ running: false, other: true }), 'toggle');
});

test('clickAction: start, cancel while pending, otherwise toggle mute', () => {
  assert.strictEqual(clickAction({ running: false }), 'start');
  assert.strictEqual(clickAction({ running: true, pendingLeft: 1 }), 'cancel');
  assert.strictEqual(clickAction({ running: true, pendingLeft: null }), 'toggle');
});

test('expandHome', () => {
  assert.strictEqual(expandHome('~/Downloads/mic', '/Users/x'), '/Users/x/Downloads/mic');
  assert.strictEqual(expandHome('/abs', '/Users/x'), '/abs');
});

test('focusUpdate: claim on focus, release only our own claim on blur', () => {
  assert.deepStrictEqual(focusUpdate(null, 'a', true), { window: 'a' });
  assert.deepStrictEqual(focusUpdate({ window: 'a' }, 'a', false), { window: null });
  assert.strictEqual(focusUpdate({ window: 'b' }, 'a', false), null);
});

test('session voice commands are handled here or by Claude Code', () => {
  assert.strictEqual(SESSION_COMMANDS.next_session, 'mic.nextSession');
  assert.strictEqual(SESSION_COMMANDS.next_window, undefined);
});

test('pickTab cycles Claude tabs across groups, skipping other editors', () => {
  const tab = (isClaude, isActive = false) => ({ isClaude, isActive });
  const groups = [
    { viewColumn: 1, isActive: true, tabs: [tab(true), tab(false), tab(true, true)] },
    { viewColumn: 2, isActive: false, tabs: [tab(true, true)] },
  ];
  assert.deepStrictEqual(pickTab(groups, 1), { viewColumn: 2, index: 0 });
  assert.deepStrictEqual(pickTab(groups, -1), { viewColumn: 1, index: 0 });
  assert.strictEqual(pickTab([{ viewColumn: 1, isActive: true, tabs: [tab(true, true)] }], 1), null);
  assert.deepStrictEqual(
    pickTab([{ viewColumn: 1, isActive: true, tabs: [tab(false, true), tab(true)] }], 1),
    { viewColumn: 1, index: 1 }
  );
});

test('statusFor shows what the daemon is hearing', () => {
  const on = { running: true, ready: true };
  assert.match(statusFor({ ...on, phase: 'hearing', pendingLeft: 2 }).text, /hearing/);
  assert.match(statusFor({ ...on, phase: 'transcribing' }).text, /transcribing/);
  assert.match(statusFor({ ...on, phase: 'heard' }).text, /heard/);
  assert.match(statusFor({ ...on, phase: 'heard', pendingLeft: 2 }).text, /sending in 2s/);
  assert.match(statusFor({ ...on, phase: 'hearing', muted: true }).text, /muted/);
  assert.match(statusFor({ other: true, phase: 'hearing', running: true, ready: true }).text, /hearing/);
});

test('new session opens a new tab', () => {
  assert.strictEqual(SESSION_COMMANDS.new_session, 'claude-vscode.editor.open');
});

test('Esc only force stops while mic is doing something', () => {
  assert.strictEqual(isBusy({ phase: null, pendingUntil: null }), false);
  assert.strictEqual(isBusy({ phase: 'heard', pendingUntil: null }), false);
  assert.strictEqual(isBusy({ phase: 'hearing' }), true);
  assert.strictEqual(isBusy({ phase: null, pendingUntil: 123 }), true);
  assert.strictEqual(isBusy({ phase: 'hearing', muted: true }), false);
});

test('resolveProject: setting, then an existing install, then the default for a new one', () => {
  const has = (...found) => (p) => found.includes(p);
  assert.strictEqual(resolveProject('~/x/mic', '/h', has()), '/h/x/mic');
  assert.strictEqual(resolveProject('', '/h', has('/h/Downloads/mic/pyproject.toml', '/h/mic/pyproject.toml')), '/h/Downloads/mic');
  assert.strictEqual(resolveProject('', '/h', has('/h/mic/pyproject.toml')), '/h/mic');
  assert.strictEqual(resolveProject('', '/h', has()), '/h/mic');
});

test('pickTabAt picks the nth Claude tab across groups', () => {
  const groups = [
    { viewColumn: 1, isActive: true, tabs: [{ isClaude: false }, { isClaude: true }, { isClaude: true }] },
    { viewColumn: 2, isActive: false, tabs: [{ isClaude: true }] },
  ];
  assert.deepStrictEqual(pickTabAt(groups, 1), { viewColumn: 1, index: 1 });
  assert.deepStrictEqual(pickTabAt(groups, 3), { viewColumn: 2, index: 0 });
  assert.strictEqual(pickTabAt(groups, 4), null);
  assert.strictEqual(pickTabAt([], 1), null);
});

test('fresh: marker files expire', () => {
  assert.strictEqual(fresh(null, 1000, 500), false);
  assert.strictEqual(fresh(900, 1000, 500), true);
  assert.strictEqual(fresh(400, 1000, 500), false);
  assert.strictEqual(fresh(2000, 1000, 500), false); // a clock jump must not keep it alive
});

test('focusUpdate carries the workspace folder when there is one', () => {
  assert.deepStrictEqual(focusUpdate(null, 'a', true, '/work/app'), { window: 'a', folder: '/work/app' });
  assert.deepStrictEqual(focusUpdate(null, 'a', true, ''), { window: 'a' });
});

test('status bar shows what Claude Code is waiting for, below mic activity', () => {
  const on = { running: true, ready: true };
  assert.match(statusFor({ ...on, approval: true }).text, /approval needed/);
  assert.match(statusFor({ ...on, done: true }).text, /Claude finished/);
  assert.match(statusFor({ ...on, approval: true, phase: 'hearing' }).text, /hearing/);
  assert.match(statusFor({ ...on, approval: true, muted: true }).text, /muted/);
  assert.match(statusFor({ other: true, running: false, approval: true }).text, /approval needed/);
  assert.strictEqual(statusFor(on).text, '$(mic) mic');
});

test('a shared window shows the phases and the mute of the owner daemon', () => {
  const { statusFor } = require('../lib');
  assert.match(statusFor({ other: true, phase: 'hearing' }).text, /hearing/);
  assert.match(statusFor({ other: true, phase: 'transcribing' }).text, /transcribing/);
  assert.match(statusFor({ other: true, muted: true }).text, /muted \(shared\)/);
});

test('statusFor warns when the microphone delivers nothing and says when speech was ignored', () => {
  const { statusFor } = require('../lib');
  const on = { running: true, ready: true };
  assert.match(statusFor({ ...on, input: { ok: false, reason: 'silent' } }).text, /only silence/);
  assert.match(statusFor({ ...on, input: { ok: false, reason: 'no_audio' } }).text, /no input/);
  assert.ok(statusFor({ ...on, input: { ok: false, reason: 'silent' } }).warn);
  assert.match(statusFor({ other: true, input: { ok: false, reason: 'no_audio' } }).text, /no input/);
  assert.match(statusFor({ ...on, ignoredRecent: true }).text, /ignored/);
  assert.match(statusFor({ ...on, ignoredRecent: true }).tooltip, /not the focused window/);
  assert.strictEqual(statusFor({ ...on, input: { ok: true } }).text, '$(mic) mic');
  // what is happening right now wins over the notices
  assert.match(statusFor({ ...on, ignoredRecent: true, pendingLeft: 2 }).text, /sending in/);
});

test('detailsFor lists where the daemon runs, the microphone and the last speech', () => {
  const { detailsFor, ago } = require('../lib');
  const now = 1_000_000;
  const own = detailsFor({ running: true, ready: true, device: 'MacBook Pro Microphone', autoSend: 2.4,
    heardAt: now - 12_000, ignoredAt: now - 180_000, startedAt: now - 7_200_000 }, now);
  assert.deepStrictEqual(own, [
    'Daemon: this window, up 2 h',
    'Microphone: MacBook Pro Microphone',
    'Listening: on',
    'Auto-send: 2.4 s after you stop',
    'Last heard: 12 s ago',
    'Last ignored: 3 min ago (VS Code was not focused)',
    'Types into: the focused VS Code window',
  ]);
  const shared = detailsFor({ other: true, owner: 'task', muted: true, input: { ok: false, reason: 'silent' } }, now);
  assert.strictEqual(shared[0], 'Daemon: in another window (task)');
  assert.strictEqual(shared[1], 'Microphone: system default (only silence)');
  assert.strictEqual(shared[2], 'Listening: off (muted)');
  assert.strictEqual(shared[3], 'Last heard: nothing yet');
  assert.deepStrictEqual(detailsFor({ running: false }, now), ['Daemon: not running']);
  assert.strictEqual(ago(now - 59_000, now), '59 s ago');
});

test('every status has a color: red background when the microphone is off or broken', () => {
  const { statusFor, colorsFor, TONES } = require('../lib');
  const on = { running: true, ready: true };
  const cases = [
    [{ ...on }, { color: 'charts.green' }],
    [{ ...on, phase: 'hearing' }, { color: 'charts.red' }],
    [{ ...on, phase: 'transcribing' }, { color: 'charts.blue' }],
    [{ ...on, pendingLeft: 2 }, { background: 'statusBarItem.warningBackground' }],
    [{ ...on, muted: true }, { background: 'statusBarItem.errorBackground' }],
    [{ other: true, muted: true }, { background: 'statusBarItem.errorBackground' }],
    [{ ...on, input: { ok: false, reason: 'silent' } }, { background: 'statusBarItem.errorBackground' }],
    [{ ...on, approval: true }, { background: 'statusBarItem.warningBackground' }],
    [{ running: false }, { color: 'disabledForeground' }],
    [{ other: true }, { color: 'charts.green' }],
  ];
  for (const [s, want] of cases) assert.deepStrictEqual(colorsFor(statusFor(s)), want, statusFor(s).text);
  assert.deepStrictEqual(colorsFor(statusFor(on), false), {});
  const states = [{ running: false }, { running: true }, { ...on }, { ...on, muted: true }, { ...on, phase: 'heard' },
    { ...on, ignoredRecent: true }, { ...on, done: true }, { other: true }];
  for (const s of states) assert.ok(TONES[statusFor(s).tone], `no tone for ${statusFor(s).text}`);
});
