const { spawn } = require('node:child_process');
const { randomBytes } = require('node:crypto');
const { existsSync } = require('node:fs');
const path = require('node:path');
const { createInterface } = require('node:readline');
const { app, BrowserWindow, dialog, session, shell } = require('electron');

const windows = process.platform === 'win32';
const root = path.resolve(__dirname, '../..');
let backend;
let backendClosed;
let studioWindow;
let quitting = false;
let failed = false;

function backendCommand() {
  if (app.isPackaged) {
    const name = windows ? 'embeddyn-studio-backend.exe' : 'embeddyn-studio-backend';
    return [path.join(process.resourcesPath, 'backend', name), ['--electron']];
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
  dialog.showErrorBox('Embeddyn Local Studio', error.message);
  app.quit();
}

async function startBackend(token) {
  const [command, args] = backendCommand();
  const child = spawn(command, args, {
    cwd: app.isPackaged ? app.getPath('home') : root,
    env: { ...process.env, EMBEDDYN_DESKTOP_TOKEN: token },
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
        `The Studio backend exited (${signal ?? code}).\n${diagnostics.trim()}`.trim(),
      );
      onExit(error);
    });
  });

  let timer;
  try {
    const port = await new Promise((resolve, reject) => {
      onExit = reject;
      child.once('error', reject);
      timer = setTimeout(() => reject(new Error('The Studio backend did not start within 60 seconds.')), 60_000);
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

async function openStudio() {
  const token = randomBytes(32).toString('hex');
  const origin = await startBackend(token);
  if (quitting || failed) return;

  const studioSession = session.fromPartition('embeddyn-studio');
  await studioSession.setProxy({ mode: 'direct' });
  if (quitting || failed) return;
  studioSession.setPermissionRequestHandler((_contents, _permission, respond) => respond(false));
  studioSession.setPermissionCheckHandler(() => false);
  studioSession.webRequest.onBeforeRequest(
    { urls: ['http://*/*', 'https://*/*', 'ws://*/*', 'wss://*/*'] },
    (request, respond) => respond({ cancel: new URL(request.url).origin !== origin }),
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

  studioWindow = new BrowserWindow({
    title: 'Embeddyn Local Studio',
    width: 1440,
    height: 900,
    show: false,
    webPreferences: {
      session: studioSession,
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
    },
  });
  const guardNavigation = event => {
    const target = new URL(event.url);
    if (!event.isMainFrame || target.origin !== origin || target.pathname !== '/') event.preventDefault();
  };
  studioWindow.webContents.on('will-frame-navigate', guardNavigation);
  studioWindow.webContents.on('will-redirect', guardNavigation);
  studioWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url === `${origin}/api/docs`) shell.openExternal(url).catch(console.error);
    return { action: 'deny' };
  });
  const window = studioWindow;
  studioWindow.on('closed', () => { studioWindow = undefined; });
  await window.loadURL(origin);
  if (!window.isDestroyed()) window.show();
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
  app.whenReady().then(openStudio).catch(fail);
} else {
  app.quit();
}
