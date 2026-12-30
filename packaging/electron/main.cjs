const { spawn } = require('node:child_process');
const { randomBytes } = require('node:crypto');
const { existsSync, readFileSync } = require('node:fs');
const path = require('node:path');
const { createInterface } = require('node:readline');
const { app, BrowserWindow, dialog, ipcMain, Menu, session, shell } = require('electron');
const spelling = require('./spelling.cjs');

const windows = process.platform === 'win32';
const root = path.resolve(__dirname, '../..');
let backend;
let backendClosed;
let studioWindow;
let quitting = false;
let failed = false;
let told = false;        // the system or a signal ends it: nobody is there to answer

const ICON = path.join(__dirname, windows ? 'embeddyn.ico' : '512x512.png');       // only beside a window of desktopwindow.py

function backendCommand() {
  if (app.isPackaged) {
    const name = windows ? 'embeddyn-studio-backend.exe' : 'embeddyn-studio-backend';
    const own = path.join(process.resourcesPath, 'backend', name);
    if (existsSync(own)) return [own, ['--electron']];
    // the window of a source checkout (embeddyn/desktopwindow.py): the Python it was installed with
    const checkout = path.join(__dirname, 'python.json');
    if (existsSync(checkout)) {
      const { python, folder } = JSON.parse(readFileSync(checkout, 'utf8'));
      return [python, ['-m', 'embeddyn.local.desktop'], folder];
    }
    // the Windows setup program: this is <program>/desktop, beside embeddyn.exe
    return [path.join(process.resourcesPath, '../..', windows ? 'embeddyn.exe' : 'embeddyn'), ['--electron']];
  }
  const args = ['-m', 'embeddyn.local.desktop'];
  if (process.env.EMBEDDYN_PYTHON) return [process.env.EMBEDDYN_PYTHON, args];
  const interpreter = windows ? 'Scripts/python.exe' : 'bin/python';
  const venv = path.join(root, '.venv', interpreter);
  if (existsSync(venv)) return [venv, args];
  if (process.env.VIRTUAL_ENV) return [path.join(process.env.VIRTUAL_ENV, interpreter), args];
  return windows ? ['py', ['-3', ...args]] : ['python3', args];
}

function fail(error) {
  if (quitting || failed) return;
  failed = true;
  console.error(error);
  dialog.showErrorBox('embeddyn Lab', error.message);
  app.quit();
}

async function startBackend(token) {
  const [command, args, folder] = backendCommand();
  const env = { ...process.env, EMBEDDYN_DESKTOP_TOKEN: token };
  // starter-electron.sh may point Electron's TMPDIR at a socket-capable dir; the backend keeps the user's own.
  if ('EMBEDDYN_BACKEND_TMPDIR' in env) {
    if (env.EMBEDDYN_BACKEND_TMPDIR) env.TMPDIR = env.EMBEDDYN_BACKEND_TMPDIR;
    else delete env.TMPDIR;
    delete env.EMBEDDYN_BACKEND_TMPDIR;
  }
  const child = spawn(command, args, {
    cwd: folder ?? (app.isPackaged ? app.getPath('home') : root),
    env,
    stdio: ['pipe', 'pipe', 'pipe'],
    windowsHide: true,
  });
  backend = child;
  child.stdin.on('error', () => {}); // The process may exit before the pipe closes.
  let diagnostics = '';
  child.stderr.setEncoding('utf8');
  child.stderr.on('data', chunk => {
    console.error(chunk.trimEnd());
    diagnostics = (diagnostics + chunk).slice(-2000);
  });

  let onExit;
  backendClosed = new Promise(resolve => {
    child.once('close', (code, signal) => {
      backend = undefined;
      resolve();
      const error = new Error(
        `The embeddyn Lab backend exited (${signal ?? code}).\n${diagnostics.trim()}`.trim(),
      );
      onExit(error);
    });
  });

  let timer;
  try {
    const port = await new Promise((resolve, reject) => {
      onExit = reject;
      child.once('error', reject);
      timer = setTimeout(() => reject(new Error('The embeddyn Lab backend did not start within 60 seconds.')), 60_000);
      createInterface({ input: child.stdout }).on('line', line => {
        const match = /^EMBEDDYN_READY ([0-9]{1,5})$/.exec(line);
        const port = Number(match?.[1]);
        if (port > 0 && port <= 65535) resolve(port);
      });
    });
    onExit = fail;
    return `http://127.0.0.1:${port}`;
  } finally {
    clearTimeout(timer);
  }
}

function sameOrLoopback(url) {
  const target = new URL(url);
  return target.hostname === '127.0.0.1' || target.hostname === 'localhost';
}

/** Shown at once: the first start of a new installation takes half a minute, while a virus scanner reads the program. */
function startingWindow() {
  const page = '<title>embeddyn Lab</title><body style="margin:0;height:100vh;display:grid;place-content:center;text-align:center;'
    + 'background:#15181c;color:#d8dee6;font:15px system-ui,sans-serif">embeddyn Lab is starting…'
    + '<div style="margin-top:6px;font-size:12px;color:#8b96a3">The first start can take half a minute.</div>';
  const window = new BrowserWindow({ width: 360, height: 130, frame: false, resizable: false, backgroundColor: '#15181c',
    ...(existsSync(ICON) ? { icon: ICON } : {}), webPreferences: { nodeIntegration: false, contextIsolation: true, sandbox: true } });
  window.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(page)}`).catch(() => {});   // closed early
  return window;
}

/** A page with unsaved work holds its window. A browser asks then; Electron only keeps the window open, without a word. */
function askBeforeLeaving(window) {
  window.webContents.on('will-prevent-unload', event => {
    const answer = told ? 1 : dialog.showMessageBoxSync(window, {
      type: 'question', title: 'embeddyn Lab', message: 'Leave without saving?', detail: 'There are changes that are not saved. They will be lost.',
      buttons: ['Stay', 'Leave without saving'], defaultId: 0, cancelId: 0, noLink: true,
    });
    if (answer === 1) event.preventDefault();        // of the holding: the window goes
  });
}

async function openStudio() {
  const starting = startingWindow();
  const token = randomBytes(32).toString('hex');
  const origin = await startBackend(token);
  if (quitting || failed) return;

  // Kept on disk for the words one adds to the spell checker; all else begins anew at each start, as the port does.
  const studioSession = session.fromPartition('persist:embeddyn-studio', { cache: false });
  await studioSession.clearStorageData();
  await studioSession.setProxy({ mode: 'direct' });
  if (quitting || failed) return;
  studioSession.setPermissionRequestHandler((_contents, _permission, respond) => respond(false));
  studioSession.setPermissionCheckHandler(() => false);
  studioSession.webRequest.onBeforeRequest(
    { urls: ['http://*/*', 'https://*/*', 'ws://*/*', 'wss://*/*'] },
    // The Lab itself, and the local tools it starts and frames (the pin configurator on its own loopback port).
    (request, respond) => respond({ cancel: !sameOrLoopback(request.url) }),
  );
  studioSession.webRequest.onBeforeSendHeaders((request, respond) => {
    const requestHeaders = request.requestHeaders;
    if (new URL(request.url).origin === origin) {
      for (const name of Object.keys(requestHeaders)) {
        if (name.toLowerCase() === 'authorization') delete requestHeaders[name];
      }
      requestHeaders.Authorization = `Bearer ${token}`;
    }
    respond({ requestHeaders });
  });

  const preload = path.join(__dirname, 'preload.cjs');
  spelling.install({ app, ipcMain, session: studioSession, trusted: event => Boolean(event.senderFrame) && new URL(event.senderFrame.url).origin === origin });
  const textMenu = window => window.webContents.on('context-menu', (_event, params) => {
    if (!params.isEditable) return;
    const choose = () => {
      if (!studioWindow || studioWindow.isDestroyed()) return;
      studioWindow.focus();
      studioWindow.webContents.send('embeddyn:spelling-languages');
    };
    Menu.buildFromTemplate(spelling.textMenu(params, window.webContents, choose)).popup({ window });
  });

  studioWindow = new BrowserWindow({
    title: 'embeddyn Lab',
    width: 1440,
    height: 900,
    show: false,
    ...(existsSync(ICON) ? { icon: ICON } : {}),
    webPreferences: {
      preload,
      session: studioSession,
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
    },
  });
  textMenu(studioWindow);
  askBeforeLeaving(studioWindow);
  const guardNavigation = event => {
    const target = new URL(event.url);
    if (!event.isMainFrame) {
      // frames: the Lab's own pages and the local tools it starts (Pins workspace)
      if (target.protocol !== 'about:' && !sameOrLoopback(event.url)) event.preventDefault();
      return;
    }
    if (target.origin !== origin || target.pathname !== '/') event.preventDefault();
  };
  studioWindow.webContents.on('will-frame-navigate', guardNavigation);
  studioWindow.webContents.on('will-redirect', guardNavigation);
  studioWindow.webContents.on('did-create-window', popup => {
    textMenu(popup);
    askBeforeLeaving(popup);
    popup.webContents.on('will-frame-navigate', guardNavigation);
    popup.webContents.on('will-redirect', guardNavigation);
    popup.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  });
  studioWindow.webContents.setWindowOpenHandler(({ url }) => {
    // Pins ▸ Window and links to local tools open in the system browser.
    if (url.startsWith('http') && sameOrLoopback(url) && new URL(url).origin !== origin) shell.openExternal(url).catch(console.error);
    // the Lab's own pop-out views (scene, instruments) open as windows of the same session
    if (url.startsWith(`${origin}/`)) {
      return { action: 'allow', overrideBrowserWindowOptions: { webPreferences: { session: studioSession, nodeIntegration: false, contextIsolation: true, sandbox: true } } };
    }
    return { action: 'deny' };
  });
  const window = studioWindow;
  studioWindow.on('closed', () => { studioWindow = undefined; });
  await window.loadURL(origin);
  if (!window.isDestroyed()) window.show();
  if (!starting.isDestroyed()) starting.destroy();
}

if (app.requestSingleInstanceLock()) {
  app.on('second-instance', () => {
    if (!studioWindow) return;
    if (studioWindow.isMinimized()) studioWindow.restore();
    studioWindow.focus();
  });
  app.on('window-all-closed', () => app.quit());
  app.on('before-quit', event => {
    if (!backend) return;
    event.preventDefault();
    if (quitting) return;
    quitting = true;
    const child = backend;
    child.stdin.end();
    const timer = setTimeout(() => child.kill('SIGKILL'), 15_000);
    backendClosed.then(() => {
      clearTimeout(timer);
      app.quit();
    });
  });
  // logout, shutdown, `kill`, Ctrl+C: quit like closing the window, so the backend and its tools stop too
  for (const signal of ['SIGTERM', 'SIGINT', 'SIGHUP']) process.on(signal, () => { told = true; app.quit(); });
  app.whenReady().then(openStudio).catch(fail);
} else {
  app.quit();
}
