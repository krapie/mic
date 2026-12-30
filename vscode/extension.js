'use strict';
const vscode = require('vscode');
const { spawn } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { detailsFor, parseLine, splitLines, statusFor, clickAction, expandHome, focusUpdate, SESSION_COMMANDS, pickTab, pickTabAt, fresh, isBusy, resolveProject } = require('./lib');

// Windows share one daemon. These files let the focused window receive what the owner's daemon asks for.
const SHARED = process.env.MIC_STATE_DIR || path.join(os.homedir(), '.cache', 'mic');
const FOCUS_FILE = path.join(SHARED, 'focus.json'); // which VS Code window has focus
const RELAY_FILE = path.join(SHARED, 'relay.json'); // owner -> focused window: run a command
const CONTROL_FILE = path.join(SHARED, 'control.json'); // other window -> owner: daemon command
const ACTIVITY_FILE = path.join(SHARED, 'activity.json'); // owner -> others: what the daemon is doing
const PERMISSION_FILE = path.join(SHARED, 'permission-pending'); // written by the Claude Code hooks (mic hooks install)
const DONE_FILE = path.join(SHARED, 'claude-done');

const HOME = os.homedir();

let output;
let statusItem;
let child = null;
let stopping = false;
let tickTimer = null;
let crashTimes = [];
const ALREADY_RUNNING = 75; // daemon exit code: another daemon holds the lock
const state = { running: false, ready: false, muted: false, soft: false, other: false, pendingUntil: null };
// Shown in the tooltip and shared with the other windows: which microphone, whether audio arrives, when
// speech was last heard or ignored (spoken while VS Code was not focused), the auto-send wait.
const SHARED_FIELDS = ['muted', 'soft', 'device', 'input', 'heardAt', 'ignoredAt', 'autoSend', 'startedAt', 'owner', 'wake'];
const IGNORED_SHOWN_MS = 8000;
let ignoredTimer = null;
let phaseAt = 0;

function cfg() {
  return vscode.workspace.getConfiguration('mic');
}

const SELF = `${process.pid}-${Math.random().toString(36).slice(2, 8)}`;
let lastRelay = null;
let lastControl = null;
let lastFocusSent = null;
let lastFolderSent = null;

function readJson(file) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch {
    return null;
  }
}

function writeJson(file, data) {
  try {
    fs.mkdirSync(SHARED, { recursive: true });
    fs.writeFileSync(`${file}.${SELF}`, JSON.stringify(data));
    fs.renameSync(`${file}.${SELF}`, file); // atomic: readers never see half a file
  } catch (e) {
    output.appendLine(`could not write ${file}: ${e.message}`);
  }
}

function localFolder() {
  const f = vscode.workspace.workspaceFolders && vscode.workspace.workspaceFolders[0];
  return f && f.uri.scheme === 'file' ? f.uri.fsPath : ''; // a remote path does not exist on this Mac
}

function claimFocus(focused) {
  const update = focusUpdate(readJson(FOCUS_FILE), SELF, focused, localFolder());
  if (update) writeJson(FOCUS_FILE, update);
}

function runLocal(command, ...args) {
  Promise.resolve(vscode.commands.executeCommand(command, ...args)).catch((e) =>
    output.appendLine(`could not run ${command}: ${e}`)
  );
}

const GROUP_NAMES = ['First', 'Second', 'Third', 'Fourth', 'Fifth', 'Sixth', 'Seventh', 'Eighth'];

/**
 * Move between Claude Code tabs. With only one (or a sidebar chat), step through that chat's
 * session history instead. Claude Code lists history newest first, so "previous" is its "next".
 */
function claudeGroups() {
  return vscode.window.tabGroups.all.map((g) => ({
    viewColumn: g.viewColumn,
    isActive: g.isActive,
    tabs: g.tabs.map((t) => ({
      isClaude: t.input instanceof vscode.TabInputWebview && t.input.viewType.includes('claudeVSCodePanel'),
      isActive: t.isActive,
    })),
  }));
}

async function showTab(target) {
  const name = GROUP_NAMES[target.viewColumn - 1];
  if (name) await vscode.commands.executeCommand(`workbench.action.focus${name}EditorGroup`);
  await vscode.commands.executeCommand('workbench.action.openEditorAtIndex', target.index);
  await vscode.commands.executeCommand('claude-vscode.focus');
}

/** "Session 2": the second Claude Code tab. */
async function gotoSession(n) {
  const target = pickTabAt(claudeGroups(), Number(n));
  if (!target) {
    vscode.window.setStatusBarMessage(`mic: there is no Claude Code tab number ${n}`, 4000);
    return;
  }
  await showTab(target);
}

async function stepSession(step) {
  const target = pickTab(claudeGroups(), step);
  if (!target) {
    await vscode.commands.executeCommand(step > 0 ? 'claude-vscode.previousSession' : 'claude-vscode.nextSession');
    return;
  }
  await showTab(target);
}

/** Run a command in whichever VS Code window has focus. */
function runInFocusedWindow(command, ...args) {
  const focused = readJson(FOCUS_FILE);
  if (!focused || !focused.window || focused.window === SELF) runLocal(command, ...args);
  else writeJson(RELAY_FILE, { id: `${Date.now()}-${Math.random()}`, target: focused.window, command, args });
}

/** Send a daemon command, through the owner window if the daemon is not ours. */
function control(line) {
  if (child) send(line);
  else if (state.other) writeJson(CONTROL_FILE, { id: `${Date.now()}-${Math.random()}`, line });
}

const PHASE_MS = { hearing: 35000, transcribing: 30000, heard: 1500 }; // how long each may be shown
let phaseTimer = null;
let lastActivity = null;
let lastPhaseAt = null;

function setPhase(phase) {
  clearTimeout(phaseTimer);
  phaseAt = Date.now();
  state.phase = PHASE_MS[phase] ? phase : null;
  if (state.phase) phaseTimer = setTimeout(() => setPhase(null), PHASE_MS[state.phase]);
  render();
}

function daemonAlive() {
  try {
    const pid = parseInt(fs.readFileSync(path.join(SHARED, 'daemon.pid'), 'utf8'), 10);
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
}

/** Every 150ms: tell our daemon whether any editor window is focused, and pick up relayed requests. */
function mtime(file) {
  try {
    return fs.statSync(file).mtimeMs;
  } catch {
    return null;
  }
}

function sync() {
  const now = Date.now();
  state.approval = fresh(mtime(PERMISSION_FILE), now, 15 * 60 * 1000);
  state.done = !state.approval && fresh(mtime(DONE_FILE), now, 15 * 1000);
  const relay = readJson(RELAY_FILE);
  if (relay && relay.id !== lastRelay) {
    lastRelay = relay.id;
    if (relay.target === SELF) runLocal(relay.command, ...(relay.args || []));
  }
  if (!child) {
    const activity = state.other && readJson(ACTIVITY_FILE);
    if (activity && activity.id !== lastActivity) {
      lastActivity = activity.id;
      const ignoredBefore = state.ignoredAt;
      for (const k of SHARED_FIELDS) state[k] = activity[k];
      if (state.ignoredAt && state.ignoredAt !== ignoredBefore) showIgnoredFor();
      state.pendingUntil = activity.pendingUntil > Date.now() ? activity.pendingUntil : null;
      if (activity.phaseAt !== lastPhaseAt) {
        lastPhaseAt = activity.phaseAt;
        setPhase(activity.phase);
      } else {
        render();
      }
    }
    return;
  }
  const focus = readJson(FOCUS_FILE);
  const any = focus && focus.window ? 1 : 0;
  if (state.ready && any !== lastFocusSent) {
    lastFocusSent = any;
    send(`window ${any}`);
  }
  const folder = (focus && focus.folder) || '';
  if (state.ready && folder !== lastFolderSent) {
    lastFolderSent = folder;
    if (folder) send(`workspace ${folder}`);
  }
  const ctl = readJson(CONTROL_FILE);
  if (ctl && ctl.id !== lastControl) {
    lastControl = ctl.id;
    send(ctl.line);
  }
}

let busyContext = false;
let ignoreEscUntil = 0; // the daemon presses Esc itself for "Hey Claude, stop"

/** The Esc keybinding is only active while this context is true. */
function updateBusy() {
  const busy = Date.now() >= ignoreEscUntil && isBusy(state);
  if (busy === busyContext) return;
  busyContext = busy;
  vscode.commands.executeCommand('setContext', 'mic.busy', busy);
}

/** Tell the other windows what the daemon is doing. */
function share() {
  if (child) {
    const shared = {};
    for (const k of SHARED_FIELDS) shared[k] = state[k];
    writeJson(ACTIVITY_FILE, {
      id: `${Date.now()}-${Math.random()}`, phase: state.phase, phaseAt, pendingUntil: state.pendingUntil, ...shared,
    });
  }
}

/** Re-render when the "ignored" notice should go away. */
function showIgnoredFor() {
  clearTimeout(ignoredTimer);
  ignoredTimer = setTimeout(render, IGNORED_SHOWN_MS + 50);
}

function details() {
  return detailsFor(state, Date.now());
}

function render() {
  updateBusy();
  const pendingLeft = state.pendingUntil ? (state.pendingUntil - Date.now()) / 1000 : null;
  const ignoredRecent = !!state.ignoredAt && Date.now() - state.ignoredAt < IGNORED_SHOWN_MS;
  const s = statusFor({ ...state, ignoredRecent, pendingLeft: pendingLeft != null && pendingLeft > 0 ? pendingLeft : null });
  if (statusItem.text !== s.text) output.appendLine(`status bar: ${s.text}`);
  statusItem.text = s.text;
  const tip = new vscode.MarkdownString();
  tip.appendText(s.tooltip);
  tip.appendMarkdown('\n\n---\n\n');
  tip.appendText(details().join('\n'));
  statusItem.tooltip = tip;
  // Red only when the microphone delivers nothing; yellow for everything that wants your attention.
  const bg = s.error ? 'statusBarItem.errorBackground' : s.warn ? 'statusBarItem.warningBackground' : null;
  statusItem.backgroundColor = bg ? new vscode.ThemeColor(bg) : undefined;
  statusItem.command = 'mic.statusClick';
  statusItem.show();
}

function setPending(seconds) {
  clearInterval(tickTimer);
  tickTimer = null;
  state.pendingUntil = seconds > 0 ? Date.now() + seconds * 1000 : null;
  if (state.pendingUntil) {
    tickTimer = setInterval(() => {
      if (Date.now() >= state.pendingUntil) setPending(0);
      render();
    }, 250);
  }
  render();
}

function send(line) {
  if (child && child.stdin.writable) child.stdin.write(line + '\n');
}

function findUv() {
  const configured = cfg().get('uvPath');
  if (configured) return configured;
  for (const p of ['/opt/homebrew/bin/uv', path.join(HOME, '.local/bin/uv'), '/usr/local/bin/uv']) {
    if (fs.existsSync(p)) return p;
  }
  return 'uv';
}

function handleEvent(ev) {
  switch (ev.event) {
    case 'ready':
      state.ready = true;
      state.other = false;
      state.muted = !!ev.muted;
      state.device = ev.device || '';
      state.wake = (ev.wake && ev.wake[0]) || '';
      state.autoSend = ev.auto_send_s;
      state.startedAt = Date.now();
      state.input = { ok: true, reason: '' };
      state.owner = vscode.workspace.name || '';
      lastFocusSent = null; // sync() sends the current value
      lastFolderSent = null;
      share();
      render();
      break;
    case 'already_running':
      state.other = true;
      render();
      break;
    case 'state':
      state.muted = !!ev.muted;
      state.soft = !!ev.soft;
      if (state.muted) setPending(0);
      share();
      render();
      break;
    case 'input':
      state.input = { ok: !!ev.ok, reason: ev.reason || '' };
      share();
      render();
      break;
    case 'ignored':
      state.ignoredAt = Date.now();
      showIgnoredFor();
      share();
      render();
      break;
    case 'heard':
      state.heardAt = Date.now();
      share();
      break;
    case 'tuned':
      state.autoSend = ev.auto_send_s;
      share();
      break;
    case 'activity':
      setPhase(ev.phase);
      share();
      break;
    case 'inject':
      if (cfg().get('focusClaudeInput')) runInFocusedWindow('claude-vscode.focus');
      break;
    case 'interrupting':
      ignoreEscUntil = Date.now() + 1500;
      updateBusy();
      break;
    case 'typed':
      setPending(ev.pending_s || 0);
      share();
      break;
    case 'command':
      setPending(0);
      if (SESSION_COMMANDS[ev.name]) runInFocusedWindow(SESSION_COMMANDS[ev.name]);
      else if (ev.name.startsWith('goto_session:')) runInFocusedWindow('mic.gotoSession', Number(ev.name.split(':')[1]));
      break;
    case 'submitted':
    case 'cleared':
      setPending(0);
      share();
      break;
    case 'error':
      vscode.window.setStatusBarMessage(`mic: ${ev.message}`, 6000);
      setPending(0);
      break;
    default:
      break; // wake: already in the log
  }
}

const REPO_URL = 'https://github.com/krapie/mic.git';
const SETUP_FILE = path.join(SHARED, 'setup.json'); // set while one window downloads the daemon
let settingUp = false;
let offered = false;

function projectDir() {
  return path.resolve(resolveProject(cfg().get('projectPath'), HOME, fs.existsSync));
}

function hasProject() {
  return fs.existsSync(path.join(projectDir(), 'pyproject.toml'));
}

function toolEnv() {
  return {
    ...process.env,
    PATH: ['/opt/homebrew/bin', path.join(HOME, '.local/bin'), '/usr/local/bin', process.env.PATH || ''].join(':'),
  };
}

/** Run a command to the end, writing its output to the log. Rejects with its exit code. */
function run(cmd, args, cwd) {
  return new Promise((resolve, reject) => {
    output.appendLine(`$ ${cmd} ${args.join(' ')}`);
    const p = spawn(cmd, args, { cwd, env: toolEnv() });
    p.stdout.on('data', (d) => output.append(d.toString('utf8')));
    p.stderr.on('data', (d) => output.append(d.toString('utf8')));
    p.on('error', reject);
    p.on('close', (code) => (code === 0 ? resolve() : reject(new Error(`${cmd} exited with ${code}`))));
  });
}

async function missingTool(cmd, args, name, url) {
  try {
    await run(cmd, args, HOME);
    return false;
  } catch {
    const pick = await vscode.window.showErrorMessage(`mic: ${name} is needed to set up mic but was not found.`, 'How to install');
    if (pick) vscode.env.openExternal(vscode.Uri.parse(url));
    return true;
  }
}

function otherWindowSettingUp() {
  const s = readJson(SETUP_FILE);
  if (!s || Date.now() - s.at > 30 * 60 * 1000) return false;
  try {
    process.kill(s.pid, 0);
    return s.pid !== process.pid;
  } catch {
    return false;
  }
}

/** Download the daemon and install its dependencies, then start it. */
async function setup() {
  if (settingUp) return;
  if (hasProject()) return start();
  if (otherWindowSettingUp()) {
    vscode.window.showInformationMessage('mic: another window is setting mic up. It starts when that finishes.');
    return;
  }
  const dir = projectDir();
  if (fs.existsSync(dir) && fs.readdirSync(dir).length > 0) {
    vscode.window.showErrorMessage(`mic: ${dir} exists but is not mic. Pick another folder in "mic.projectPath".`);
    return;
  }
  if (await missingTool('git', ['--version'], 'git', 'https://git-scm.com/downloads')) return;
  const uv = findUv();
  if (await missingTool(uv, ['--version'], 'uv', 'https://docs.astral.sh/uv/getting-started/installation/')) return;
  settingUp = true;
  writeJson(SETUP_FILE, { pid: process.pid, at: Date.now() });
  output.show(true);
  try {
    await vscode.window.withProgress(
      { location: vscode.ProgressLocation.Notification, title: 'mic: setting up' },
      async (progress) => {
        progress.report({ message: `downloading to ${dir}` });
        await run('git', ['clone', '--depth', '1', REPO_URL, dir], HOME);
        progress.report({ message: 'installing dependencies' });
        await run(uv, ['sync'], dir);
      }
    );
    vscode.window.showInformationMessage('mic: ready. The first start downloads the speech model (about 1.5 GB), so it takes a few minutes.');
    start();
  } catch (e) {
    output.appendLine(`setup failed: ${e.message}`);
    vscode.window.showErrorMessage(`mic: setup failed (${e.message}).`, 'Show log').then((c) => c && output.show());
  } finally {
    settingUp = false;
    writeJson(SETUP_FILE, { pid: 0, at: 0 });
  }
}

/** The daemon is not there yet: ask once per window session before downloading anything. */
async function offerSetup() {
  if (offered || settingUp) return;
  offered = true;
  const pick = await vscode.window.showInformationMessage(
    `mic needs its voice engine (a small download, plus a 1.5 GB speech model on first start). Set it up in ${projectDir()}?`,
    'Set up',
    'Not now'
  );
  if (pick === 'Set up') await setup();
}

function start() {
  if (child) return;
  if (!hasProject()) {
    offerSetup();
    return;
  }
  const projectPathResolved = projectDir();
  const args = ['run', '--project', projectPathResolved, 'mic'];
  const configPath = cfg().get('configPath');
  if (configPath) args.push('--config', expandHome(configPath, HOME));
  args.push('run', '--events');

  stopping = false;
  const env = {
    ...process.env,
    PATH: ['/opt/homebrew/bin', path.join(HOME, '.local/bin'), '/usr/local/bin', process.env.PATH || ''].join(':'),
  };
  // Not an argument: the daemon folder is not updated with the extension, and an older one would refuse it.
  const wake = (cfg().get('wakePhrase') || '').trim();
  if (wake) env.MIC_WAKE = wake;
  output.appendLine(`$ ${findUv()} ${args.join(' ')}`);
  child = spawn(findUv(), args, { cwd: projectPathResolved, env, stdio: ['pipe', 'pipe', 'pipe'] });
  state.running = true;
  state.ready = false;
  state.other = false;
  state.pendingUntil = null;
  render();

  let buf = '';
  child.stdout.on('data', (chunk) => {
    const r = splitLines(buf, chunk.toString('utf8'));
    buf = r.rest;
    for (const line of r.lines) {
      const ev = parseLine(line);
      if (ev) handleEvent(ev);
      else if (line.trim()) output.appendLine(line);
    }
  });
  child.stderr.on('data', (chunk) => {
    const text = chunk.toString('utf8');
    if (!/Fetching \d+ files|Reconstruction complete|Download complete/.test(text)) output.append(text);
  });
  child.on('error', (e) => {
    output.appendLine(`failed to start: ${e.message}`);
    vscode.window.showErrorMessage(`mic: could not start (${e.message}). Check "mic.uvPath".`);
  });
  child.on('exit', (code, signal) => {
    output.appendLine(`daemon exited (code ${code}, signal ${signal})`);
    child = null;
    state.running = false;
    state.ready = false;
    setPhase(null);
    setPending(0);
    if (code === ALREADY_RUNNING) state.other = true;
    render();
    if (stopping || code === ALREADY_RUNNING || !cfg().get('restartOnCrash')) return;
    const now = Date.now();
    crashTimes = crashTimes.filter((t) => now - t < 60000);
    crashTimes.push(now);
    if (crashTimes.length > 3) {
      vscode.window
        .showErrorMessage('mic: the daemon keeps crashing, giving up.', 'Show log')
        .then((c) => c && output.show());
      return;
    }
    setTimeout(start, 2000);
  });
}

function stop() {
  if (!child) return;
  stopping = true;
  const c = child;
  send('quit');
  try {
    c.stdin.end();
  } catch {
    /* already closed */
  }
  setTimeout(() => {
    if (c.exitCode === null && c.signalCode === null) c.kill('SIGTERM');
  }, 1500);
}

/** Add the Claude Code hooks that tell mic about permission prompts. Asks first: it edits ~/.claude/settings.json. */
async function installHooks() {
  const yes = 'Install hooks';
  const pick = await vscode.window.showWarningMessage(
    'mic will add a few small shell hooks to ~/.claude/settings.json so it knows when Claude Code asks for ' +
      'permission and when it is done. Your other settings stay as they are and the old file is kept as ' +
      'settings.json.mic-backup.',
    { modal: true },
    yes
  );
  if (pick !== yes) return;
  if (!hasProject()) {
    vscode.window.showErrorMessage('mic: set mic up first (mic: Set up), then install the hooks.');
    return;
  }
  try {
    await run(findUv(), ['run', 'mic', 'hooks', 'install'], projectDir());
    vscode.window.showInformationMessage('mic: hooks installed. Restart your Claude Code sessions to load them.');
  } catch (e) {
    output.show();
    vscode.window.showErrorMessage(`mic: could not install the hooks (${e.message}). See the mic log.`);
  }
}

function activate(context) {
  output = vscode.window.createOutputChannel('mic');
  statusItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  context.subscriptions.push(output, statusItem);
  output.appendLine(`activated in ${vscode.env.remoteName ? 'a remote window (' + vscode.env.remoteName + ')' : 'a local window'}, pid ${process.pid}`);
  render();

  const reg = (id, fn) => context.subscriptions.push(vscode.commands.registerCommand(id, fn));
  reg('mic.start', start);
  reg('mic.stop', stop);
  reg('mic.setup', setup);
  reg('mic.toggleMute', () => control('toggle'));
  reg('mic.gotoSession', gotoSession);
  reg('mic.installHooks', installHooks);
  reg('mic.nextSession', () => stepSession(1));
  reg('mic.previousSession', () => stepSession(-1));
  reg('mic.mute', () => control('mute'));
  reg('mic.unmute', () => control('unmute'));
  reg('mic.cancelPending', () => control('cancel'));
  reg('mic.sendNow', () => control('send'));
  reg('mic.forceStop', () => {
    if (Date.now() < ignoreEscUntil) return;
    state.pendingUntil = null;
    setPhase(null);
    control('forcestop');
  });
  reg('mic.showLog', () => output.show());
  reg('mic.showStatus', () => {
    output.appendLine('--- status ---');
    for (const line of details()) output.appendLine(line);
    output.show(true);
    vscode.window.showInformationMessage(`mic: ${details().slice(0, 3).join('. ')}.`);
  });
  const walkthrough = () => vscode.commands.executeCommand('workbench.action.openWalkthrough', 'krapie.mic-voice#mic.welcome', false);
  reg('mic.openWalkthrough', walkthrough);
  if (!context.globalState.get('mic.welcomed')) {
    context.globalState.update('mic.welcomed', true);
    walkthrough();
  }
  reg('mic.statusClick', () => {
    const pendingLeft = state.pendingUntil ? (state.pendingUntil - Date.now()) / 1000 : null;
    const action = clickAction({ ...state, pendingLeft: pendingLeft > 0 ? pendingLeft : null });
    if (action === 'start') start();
    else if (action === 'cancel') control('cancel');
    else control('toggle');
  });

  // Ignore requests left over from before this window opened.
  lastRelay = (readJson(RELAY_FILE) || {}).id || null;
  lastControl = (readJson(CONTROL_FILE) || {}).id || null;
  claimFocus(vscode.window.state.focused);
  context.subscriptions.push(
    vscode.window.onDidChangeWindowState((w) => claimFocus(w.focused))
  );
  const syncTimer = setInterval(sync, 150);
  const tooltipTimer = setInterval(render, 5000); // keeps "last heard 12 s ago" current
  // If the owning window closes, the next one takes the daemon over.
  const takeOver = setInterval(() => {
    if (state.other && !child && !daemonAlive()) start();
  }, 3000);
  context.subscriptions.push({
    dispose: () => {
      clearInterval(syncTimer);
      clearInterval(tooltipTimer);
      clearInterval(takeOver);
      claimFocus(false);
    },
  });
  if (cfg().get('autoStart')) start();
}

function deactivate() {
  output.appendLine("deactivated");
  stop();
}

module.exports = { activate, deactivate };
