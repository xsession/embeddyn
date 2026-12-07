import * as vscode from 'vscode';
import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process';
import { existsSync } from 'node:fs';
import * as net from 'node:net';
import * as os from 'node:os';
import * as path from 'node:path';

interface PythonCommand {
  executable: string;
  args: string[];
  display: string;
}

interface BackendSession {
  process: ChildProcessWithoutNullStreams;
  closed: Promise<void>;
  host: string;
  port: number;
  url: string;
  cwd: string;
  python: PythonCommand;
}

let panel: vscode.WebviewPanel | undefined;
let backendSession: BackendSession | undefined;
let outputChannel: vscode.OutputChannel;
let statusBarItem: vscode.StatusBarItem;
let currentProject: string | undefined;
let renderedBackendUrl: string | undefined;

export function activate(context: vscode.ExtensionContext): void {
  outputChannel = vscode.window.createOutputChannel('Embeddyn Lab');
  statusBarItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 100);
  statusBarItem.command = 'embeddyn.openLab';
  context.subscriptions.push(outputChannel, statusBarItem);

  updateStatusBar();
  statusBarItem.show();

  context.subscriptions.push(
    vscode.commands.registerCommand('embeddyn.openLab', async () => {
      await reportErrors(() => openLab(context));
    }),
    vscode.commands.registerCommand('embeddyn.openProject', async (uri?: vscode.Uri) => {
      await reportErrors(() => openProject(context, uri));
    }),
    vscode.commands.registerCommand('embeddyn.restartBackend', async () => {
      await reportErrors(async () => {
        await stopBackend();
        const backend = await ensureBackendRunning(context);
        if (panel) {
          await renderPanel(panel, backend);
        }
        vscode.window.showInformationMessage('Embeddyn Lab backend restarted.');
      });
    }),
    vscode.commands.registerCommand('embeddyn.stopBackend', async () => {
      await reportErrors(async () => {
        await stopBackend();
        vscode.window.showInformationMessage('Embeddyn Lab backend stopped.');
      });
    }),
    vscode.commands.registerCommand('embeddyn.openInBrowser', async () => {
      await reportErrors(async () => {
        const backend = await ensureBackendRunning(context);
        await vscode.env.openExternal(vscode.Uri.parse(labUrl(backend, currentProject)));
      });
    }),
    vscode.commands.registerCommand('embeddyn.showOutput', () => {
      outputChannel.show(true);
    }),
    new vscode.Disposable(() => {
      void stopBackend();
    }),
  );
}

export function deactivate(): Thenable<void> | void {
  return stopBackend();
}

async function reportErrors(action: () => Promise<void>): Promise<void> {
  try {
    await action();
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    outputChannel.appendLine(message);
    vscode.window.showErrorMessage(message, 'Show Output').then((choice) => {
      if (choice === 'Show Output') outputChannel.show(true);
    });
  }
}

async function openLab(context: vscode.ExtensionContext, projectPath?: string): Promise<void> {
  const backend = await ensureBackendRunning(context);
  const activeColumn = vscode.window.activeTextEditor?.viewColumn ?? vscode.ViewColumn.One;
  const hadPanel = Boolean(panel);

  if (!panel) {
    panel = vscode.window.createWebviewPanel(
      'embeddyn.lab',
      'Embeddyn Lab',
      activeColumn,
      {
        enableScripts: true,
        retainContextWhenHidden: true,
      },
    );
    panel.onDidDispose(() => {
      panel = undefined;
    });
  } else {
    panel.reveal(activeColumn);
  }

  if (projectPath) {
    currentProject = path.resolve(projectPath);
  }

  if (projectPath && hadPanel && renderedBackendUrl === backend.url) {
    // The Lab listens for this message and runs its normal openPath() flow, so the
    // user's unsaved-changes confirmation is preserved instead of reloading the iframe.
    const delivered = await panel.webview.postMessage({ type: 'embeddyn-open-project', path: currentProject });
    if (delivered) {
      return;
    }
  }

  await renderPanel(panel, backend);
}

async function openProject(context: vscode.ExtensionContext, uri?: vscode.Uri): Promise<void> {
  let projectPath = uri?.scheme === 'file' ? uri.fsPath : undefined;
  if (!projectPath) {
    const picked = await vscode.window.showOpenDialog({
      title: 'Open an embeddyn Lab project',
      openLabel: 'Open in Embeddyn Lab',
      canSelectFiles: true,
      canSelectFolders: false,
      canSelectMany: false,
      filters: {
        'Embeddyn Lab projects': ['yaml', 'yml'],
        'All files': ['*'],
      },
    });
    projectPath = picked?.[0]?.fsPath;
  }
  if (!projectPath) {
    return;
  }
  if (!/\.(yaml|yml)$/i.test(projectPath)) {
    throw new Error('Embeddyn Lab projects are .yaml or .yml files.');
  }
  await openLab(context, projectPath);
}

async function renderPanel(targetPanel: vscode.WebviewPanel, backend: BackendSession): Promise<void> {
  const external = await vscode.env.asExternalUri(vscode.Uri.parse(labUrl(backend, currentProject)));
  const webview = targetPanel.webview;
  const nonce = getNonce();
  renderedBackendUrl = backend.url;

  webview.html = `<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; frame-src ${webview.cspSource} http: https:; style-src ${webview.cspSource} 'unsafe-inline'; script-src 'nonce-${nonce}';">
    <title>Embeddyn Lab</title>
    <style>
      html, body, iframe {
        width: 100%;
        height: 100%;
        margin: 0;
        padding: 0;
        border: 0;
        overflow: hidden;
        background: #16181b;
      }
    </style>
  </head>
  <body>
    <iframe id="lab" src="${escapeHtml(external.toString())}" title="Embeddyn Lab"></iframe>
    <script nonce="${nonce}">
      const frame = document.getElementById('lab');
      window.addEventListener('message', (event) => {
        if (event.data?.type === 'embeddyn-open-project' && frame?.contentWindow) {
          frame.contentWindow.postMessage(event.data, new URL(frame.src).origin);
        }
      });
    </script>
  </body>
</html>`;
}

function labUrl(backend: BackendSession, projectPath?: string): string {
  const hash = projectPath ? `#open=${encodeURIComponent(projectPath)}` : '';
  return `${backend.url}/${hash}`;
}

async function ensureBackendRunning(context: vscode.ExtensionContext): Promise<BackendSession> {
  if (backendSession && backendSession.process.exitCode === null) {
    return backendSession;
  }

  const configuration = vscode.workspace.getConfiguration('embeddyn');
  const host = String(configuration.get('host', '127.0.0.1'));
  if (!['127.0.0.1', 'localhost', '::1'].includes(host)) {
    throw new Error('Embeddyn can only be started by VS Code on a loopback host.');
  }

  const python = await resolvePython(context);
  const preferredPort = Number(configuration.get('preferredPort', 8710));
  const requestedPort = await getAvailablePort(preferredPort, host);
  const cwd = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? os.homedir();
  const args = [
    ...python.args,
    '-m',
    'embeddyn.local.vscode',
    '--host',
    host,
    '--port',
    String(requestedPort),
  ];

  outputChannel.appendLine(`Starting Embeddyn Lab with ${python.display} in ${cwd}`);
  const child = spawn(python.executable, args, {
    cwd,
    env: {
      ...process.env,
      PYTHONUNBUFFERED: '1',
    },
    stdio: ['pipe', 'pipe', 'pipe'],
    windowsHide: true,
  });

  let diagnostics = '';
  let resolveClosed: () => void = () => {};
  const closed = new Promise<void>((resolve) => {
    resolveClosed = resolve;
  });
  child.once('close', (code, signal) => {
    outputChannel.appendLine(`Embeddyn Lab backend exited (${signal ?? code ?? 'null'})`);
    resolveClosed();
    if (backendSession?.process === child) {
      backendSession = undefined;
      updateStatusBar();
    }
  });
  child.stdout.setEncoding('utf8');
  child.stderr.setEncoding('utf8');
  child.stderr.on('data', (chunk: string) => {
    diagnostics = (diagnostics + chunk).slice(-4000);
    outputChannel.append(chunk);
  });

  let port: number;
  try {
    port = await waitForReady(child, () => diagnostics);
  } catch (error) {
    child.stdin.end();
    child.kill();
    throw error;
  }

  const urlHost = host === '::1' ? '[::1]' : host;
  backendSession = {
    process: child,
    closed,
    host,
    port,
    url: `http://${urlHost}:${port}`,
    cwd,
    python,
  };
  updateStatusBar();
  outputChannel.appendLine(`Embeddyn Lab backend ready on ${backendSession.url}`);
  return backendSession;
}

async function waitForReady(child: ChildProcessWithoutNullStreams, diagnostics: () => string): Promise<number> {
  let buffer = '';
  return await new Promise<number>((resolve, reject) => {
    const timer = setTimeout(() => {
      cleanup();
      reject(new Error(`Timed out waiting for the Embeddyn Lab backend.\n${diagnostics().trim()}`.trim()));
    }, 30_000);

    const cleanup = () => {
      clearTimeout(timer);
      child.stdout.off('data', onStdout);
      child.off('error', onError);
      child.off('exit', onExit);
    };
    const onStdout = (chunk: string) => {
      outputChannel.append(chunk);
      buffer += chunk;
      const match = /EMBEDDYN_READY\s+(\d{1,5})/.exec(buffer);
      const port = Number(match?.[1]);
      if (port > 0 && port <= 65535) {
        cleanup();
        resolve(port);
      }
    };
    const onError = (error: Error) => {
      cleanup();
      reject(error);
    };
    const onExit = (code: number | null, signal: NodeJS.Signals | null) => {
      cleanup();
      reject(new Error(`The Embeddyn Lab backend exited before it was ready (${signal ?? code ?? 'null'}).\n${diagnostics().trim()}`.trim()));
    };

    child.stdout.on('data', onStdout);
    child.once('error', onError);
    child.once('exit', onExit);
  });
}

async function stopBackend(): Promise<void> {
  if (!backendSession) {
    updateStatusBar();
    return;
  }

  const session = backendSession;
  backendSession = undefined;
  updateStatusBar();
  if (session.process.exitCode !== null) {
    return;
  }

  outputChannel.appendLine('Stopping Embeddyn Lab backend...');
  session.process.stdin.end();
  const stopped = await Promise.race([
    session.closed.then(() => true),
    new Promise<boolean>((resolve) => setTimeout(() => resolve(false), 4_000)),
  ]);
  if (!stopped && session.process.exitCode === null) {
    outputChannel.appendLine('Embeddyn Lab backend did not stop through stdin; terminating it.');
    session.process.kill();
  }
}

async function resolvePython(context: vscode.ExtensionContext): Promise<PythonCommand> {
  const configuration = vscode.workspace.getConfiguration('embeddyn');
  const configured = String(configuration.get('pythonPath', '')).trim();
  const candidates: PythonCommand[] = [];
  const add = (executable: string, args: string[] = [], display = executable) => {
    if (executable && !candidates.some((candidate) => candidate.executable === executable && candidate.args.join(' ') === args.join(' '))) {
      candidates.push({ executable, args, display });
    }
  };

  if (configured) {
    add(configured, [], `configured Python (${configured})`);
  } else {
    if (process.env.EMBEDDYN_PYTHON) {
      add(process.env.EMBEDDYN_PYTHON, [], `EMBEDDYN_PYTHON (${process.env.EMBEDDYN_PYTHON})`);
    }

    const roots = new Set<string>();
    for (const folder of vscode.workspace.workspaceFolders ?? []) {
      if (folder.uri.scheme === 'file') roots.add(folder.uri.fsPath);
    }
    roots.add(path.resolve(context.extensionPath, '..', '..'));

    for (const root of roots) {
      const windowsPython = path.join(root, '.venv', 'Scripts', 'python.exe');
      const posixPython = path.join(root, '.venv', 'bin', 'python');
      if (existsSync(windowsPython)) add(windowsPython);
      if (existsSync(posixPython)) add(posixPython);
    }

    if (process.platform === 'win32') {
      add('py', ['-3'], 'py -3');
      add('python');
    } else {
      add('python3');
      add('python');
    }
  }

  for (const candidate of candidates) {
    if (await canImportLab(candidate)) {
      return candidate;
    }
    outputChannel.appendLine(`Python candidate is not usable: ${candidate.display}`);
  }

  const hint = configured
    ? `Check embeddyn.pythonPath: ${configured}`
    : 'Run bootstrap in the embeddyn checkout, install embeddyn into Python, or set embeddyn.pythonPath.';
  throw new Error(`No Python environment with a working embeddyn Lab installation was found. ${hint}`);
}

async function canImportLab(candidate: PythonCommand): Promise<boolean> {
  return await new Promise<boolean>((resolve) => {
    let settled = false;
    const finish = (value: boolean) => {
      if (!settled) {
        settled = true;
        resolve(value);
      }
    };
    const child = spawn(
      candidate.executable,
      [...candidate.args, '-c', 'import embeddyn.local.vscode'],
      { stdio: 'ignore', windowsHide: true },
    );
    child.once('error', () => finish(false));
    child.once('exit', (code) => finish(code === 0));
  });
}

async function getAvailablePort(preferredPort: number, host: string): Promise<number> {
  if (!(await isPortOpen(preferredPort, host))) {
    return preferredPort;
  }
  return await getFreePort(host);
}

async function isPortOpen(port: number, host: string): Promise<boolean> {
  return await new Promise<boolean>((resolve) => {
    const socket = new net.Socket();
    socket.once('connect', () => {
      socket.destroy();
      resolve(true);
    });
    socket.once('error', () => {
      socket.destroy();
      resolve(false);
    });
    socket.connect(port, host);
  });
}

async function getFreePort(host: string): Promise<number> {
  return await new Promise<number>((resolve, reject) => {
    const server = net.createServer();
    server.on('error', reject);
    server.listen(0, host, () => {
      const address = server.address();
      if (!address || typeof address === 'string') {
        server.close(() => reject(new Error('Could not determine a free port')));
        return;
      }
      const { port } = address;
      server.close((error) => {
        if (error) {
          reject(error);
          return;
        }
        resolve(port);
      });
    });
  });
}

function updateStatusBar(): void {
  if (!statusBarItem) {
    return;
  }
  if (backendSession) {
    statusBarItem.text = `$(plug) Embeddyn ${backendSession.port}`;
    statusBarItem.tooltip = `Embeddyn Lab backend running on ${backendSession.url}`;
  } else {
    statusBarItem.text = '$(play) Embeddyn Lab';
    statusBarItem.tooltip = 'Open Embeddyn Lab';
  }
}

function getNonce(): string {
  const chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789';
  let value = '';
  for (let index = 0; index < 32; index += 1) {
    value += chars.charAt(Math.floor(Math.random() * chars.length));
  }
  return value;
}

function escapeHtml(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('"', '&quot;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;');
}
