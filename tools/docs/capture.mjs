// Screenshots and screen recordings of the Lab for the documentation: a headless Chrome driven over its debugging
// protocol, with a pointer and a caption bar drawn into the page so a recording reads as a tutorial.
//
// Needs Node 22 or newer (its built-in WebSocket and fetch), Chrome or Chromium ($CHROME, else on the path) and,
// for recordings, ffmpeg. No npm packages.
import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function chromeExecutable() {
  if (process.env.CHROME) return process.env.CHROME;
  for (const name of ['chromium', 'chromium-browser', 'google-chrome', 'google-chrome-stable', 'chrome']) {
    const found = spawnSync('which', [name], { encoding: 'utf8' }).stdout.trim();
    if (found) return found;
  }
  throw new Error('Chrome not found: set CHROME to its executable');
}

const OVERLAY = `(() => {
  if (document.getElementById('cap-pointer')) return;
  const style = document.createElement('style');
  style.textContent = \`
    #cap-pointer{position:fixed;left:0;top:0;width:22px;height:22px;z-index:2147483647;pointer-events:none;
      transition:transform .45s cubic-bezier(.3,.1,.2,1);transform:translate(-40px,-40px)}
    #cap-pointer svg{filter:drop-shadow(0 1px 2px rgba(0,0,0,.6))}
    #cap-ring{position:fixed;left:0;top:0;width:34px;height:34px;margin:-17px 0 0 -17px;border-radius:50%;
      border:3px solid #ffd60a;z-index:2147483646;pointer-events:none;opacity:0}
    #cap-ring.on{animation:cap-ring .5s ease-out}
    @keyframes cap-ring{0%{opacity:.95;transform:scale(.3)}100%{opacity:0;transform:scale(1.5)}}
    #cap-caption{position:fixed;left:50%;bottom:26px;transform:translateX(-50%);max-width:78%;z-index:2147483645;
      pointer-events:none;background:rgba(12,16,24,.93);color:#fff;font:500 19px/1.4 system-ui,sans-serif;
      padding:12px 22px;border-radius:10px;border:1px solid rgba(255,255,255,.2);text-align:center;
      box-shadow:0 8px 28px rgba(0,0,0,.5);opacity:0;transition:opacity .25s}
    #cap-caption.on{opacity:1}
    #cap-caption small{display:block;font-size:14px;font-weight:400;color:#b8c4d6;margin-top:3px}
    #cap-card{position:fixed;inset:0;z-index:2147483644;pointer-events:none;display:none;align-items:center;
      justify-content:center;flex-direction:column;gap:14px;background:#0c1018;color:#fff;
      font:600 40px/1.25 system-ui,sans-serif;text-align:center;padding:0 12%}
    #cap-card.on{display:flex}
    #cap-card small{font-size:21px;font-weight:400;color:#b8c4d6;line-height:1.5}\`;
  document.head.append(style);
  const pointer = document.createElement('div');
  pointer.id = 'cap-pointer';
  pointer.innerHTML = '<svg viewBox="0 0 22 22" width="22" height="22"><path d="M3 2l15 8-6.5 1.8L8.8 19z" fill="#fff" stroke="#111" stroke-width="1.4" stroke-linejoin="round"/></svg>';
  const ring = document.createElement('div'); ring.id = 'cap-ring';
  const caption = document.createElement('div'); caption.id = 'cap-caption';
  const card = document.createElement('div'); card.id = 'cap-card';
  document.body.append(card, caption, ring, pointer);
})()`;

export class Page {
  constructor(socket, size) {
    this.socket = socket;
    this.size = size;
    this.next = 1;
    this.pending = new Map();
    this.listeners = new Map();
    this.frames = [];
    this.marks = [];
    this.captions = [];
    this.recording = null;
    socket.addEventListener('message', (event) => {
      const message = JSON.parse(event.data);
      if (message.id) {
        const waiter = this.pending.get(message.id);
        this.pending.delete(message.id);
        if (message.error) waiter?.reject(new Error(`${waiter.method}: ${message.error.message}`));
        else waiter?.resolve(message.result);
      } else for (const handler of this.listeners.get(message.method) ?? []) handler(message.params);
    });
  }

  send(method, params = {}) {
    const id = this.next++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject, method });
      this.socket.send(JSON.stringify({ id, method, params }));
    });
  }

  on(method, handler) { this.listeners.set(method, [...(this.listeners.get(method) ?? []), handler]); }

  async goto(url, settle = 1200) {
    await this.send('Page.navigate', { url });
    await sleep(settle);
    await this.eval(OVERLAY);
  }

  /** Rewrite text on the page while it is shown: [[from, to], ...], for the folders of the computer that records.
   *  Only text is changed, never the value of a field. Call it after goto. */
  async scrub(pairs) {
    if (!pairs.length) return;
    await this.eval(`(() => {
      const pairs = ${JSON.stringify(pairs)};
      const fix = (node) => { let t = node.nodeValue; for (const [from, to] of pairs) if (t.includes(from)) t = t.split(from).join(to); if (t !== node.nodeValue) node.nodeValue = t; };
      const sweep = (root) => { if (root.nodeType === 3) return fix(root); const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); while (w.nextNode()) fix(w.currentNode); };
      sweep(document.body);
      new MutationObserver((changes) => { for (const c of changes) { if (c.type === 'characterData') fix(c.target); for (const n of c.addedNodes) sweep(n); } })
        .observe(document.body, { subtree: true, childList: true, characterData: true });
    })()`);
  }

  /** Run an expression in the page, or in the frame whose address starts with `frame`. Promises are awaited. */
  async eval(expression, { frame } = {}) {
    const params = { expression, awaitPromise: true, returnByValue: true };
    if (frame) {
      const { frameTree } = await this.send('Page.getFrameTree');
      const child = (frameTree.childFrames ?? []).map((c) => c.frame).find((f) => f.url.startsWith(frame));
      if (!child) throw new Error(`no frame at ${frame}`);
      params.contextId = (await this.send('Page.createIsolatedWorld', { frameId: child.id, worldName: 'capture' })).executionContextId;
    }
    const result = await this.send('Runtime.evaluate', params);
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description ?? result.exceptionDetails.text);
    return result.result.value;
  }

  /** The centre and box of an element: a CSS selector, optionally with `text` (its text, title or label). */
  async locate(selector, { text, frame, frameElement, nth = 0 } = {}) {
    const find = `(() => {
      const wanted = ${JSON.stringify(text ?? null)};
      const norm = (v) => String(v ?? '').replace(/\\s+/g, ' ').trim();
      const all = [...document.querySelectorAll(${JSON.stringify(selector)})].filter((e) => {
        const r = e.getBoundingClientRect();
        if (!r.width || !r.height) return false;
        return wanted === null || norm(e.textContent) === wanted || norm(e.title) === wanted
          || norm(e.getAttribute('aria-label')) === wanted || norm(e.value) === wanted;
      });
      const e = all[${nth}];
      if (!e) return null;
      e.scrollIntoView({ block: 'nearest', inline: 'nearest' });
      const r = e.getBoundingClientRect();
      return { x: r.left, y: r.top, width: r.width, height: r.height };
    })()`;
    const box = await this.eval(find, { frame });
    if (!box) throw new Error(`not found: ${selector}${text ? ` "${text}"` : ''}`);
    if (frame) {
      const offset = await this.eval(`(() => { const r = document.querySelector(${JSON.stringify(frameElement ?? 'iframe')}).getBoundingClientRect(); return { x: r.left, y: r.top }; })()`);
      box.x += offset.x;
      box.y += offset.y;
    }
    return { ...box, cx: box.x + box.width / 2, cy: box.y + box.height / 2 };
  }

  async waitFor(selector, options = {}, timeout = 30000) {
    const until = Date.now() + timeout;
    for (;;) {
      try { return await this.locate(selector, options); } catch (error) { if (Date.now() > until) throw error; }
      await sleep(250);
    }
  }

  async waitUntil(expression, { frame, timeout = 120000, every = 400 } = {}) {
    const until = Date.now() + timeout;
    for (;;) {
      if (await this.eval(expression, { frame }).catch(() => false)) return;
      if (Date.now() > until) throw new Error(`timed out waiting for ${expression.slice(0, 80)}`);
      await sleep(every);
    }
  }

  async pointer(x, y, pause = 520) {
    await this.eval(`(() => { const p = document.getElementById('cap-pointer'); if (p) p.style.transform = 'translate(${Math.round(x)}px,${Math.round(y)}px)'; })()`);
    await this.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x, y });
    await sleep(pause);
  }

  async clickAt(x, y) {
    await this.pointer(x, y);
    await this.eval(`(() => { const r = document.getElementById('cap-ring'); if (!r) return; r.style.left = '${Math.round(x)}px'; r.style.top = '${Math.round(y)}px'; r.classList.remove('on'); void r.offsetWidth; r.classList.add('on'); })()`);
    await this.send('Input.dispatchMouseEvent', { type: 'mousePressed', x, y, button: 'left', clickCount: 1 });
    await this.send('Input.dispatchMouseEvent', { type: 'mouseReleased', x, y, button: 'left', clickCount: 1 });
    await sleep(350);
  }

  async click(selector, options = {}) {
    const box = await this.waitFor(selector, options, options.timeout ?? 20000);
    await this.clickAt(box.cx, box.cy);
    return box;
  }

  /** Replace the text of the focused field. */
  async type(text, { clear = true } = {}) {
    if (clear) {
      await this.send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'a', code: 'KeyA', modifiers: 2, windowsVirtualKeyCode: 65, commands: ['selectAll'] });
      await this.send('Input.dispatchKeyEvent', { type: 'keyUp', key: 'a', code: 'KeyA', modifiers: 2, windowsVirtualKeyCode: 65 });
    }
    for (const ch of text) {
      await this.send('Input.insertText', { text: ch });
      await sleep(55);
    }
  }

  async key(key, code = key, virtual = 0) {
    const text = key === 'Enter' ? '\r' : undefined;
    await this.send('Input.dispatchKeyEvent', { type: 'keyDown', key, code, windowsVirtualKeyCode: virtual || (key === 'Enter' ? 13 : 0), text });
    await this.send('Input.dispatchKeyEvent', { type: 'keyUp', key, code, windowsVirtualKeyCode: virtual || (key === 'Enter' ? 13 : 0) });
  }

  /** A caption at the bottom of the picture; `hold` ms are kept at full length in a recording. */
  async caption(text, detail = '', hold = 0) {
    await this.eval(OVERLAY);
    this.captions.push({ time: Date.now() / 1000, text: [text, detail].filter(Boolean).join(' - ').replace(/<[^>]+>/g, '') });
    await this.eval(`(() => { const c = document.getElementById('cap-caption'); c.innerHTML = ${JSON.stringify(text ? `${text}${detail ? `<small>${detail}</small>` : ''}` : '')}; c.classList.toggle('on', ${text ? 'true' : 'false'}); })()`);
    if (hold) await this.hold(hold);
  }

  /** A full-screen title card. */
  async card(title, detail = '', hold = 3500) {
    await this.eval(OVERLAY);
    this.captions.push({ time: Date.now() / 1000, text: [title, detail].filter(Boolean).join(' - ').replace(/<[^>]+>/g, '') });
    await this.eval(`(() => { const c = document.getElementById('cap-card'); c.innerHTML = ${JSON.stringify(title ? `${title}${detail ? `<small>${detail}</small>` : ''}` : '')}; c.classList.toggle('on', ${title ? 'true' : 'false'}); })()`);
    if (title && hold) await this.hold(hold);
  }

  /** Stay on the current picture for `ms`: a recording keeps this time even where it shortens idle stretches. */
  async hold(ms) {
    const from = Date.now() / 1000;
    await sleep(ms);
    this.marks.push({ from, to: Date.now() / 1000, speed: 1 });
  }

  /** Run `work` and play that stretch `speed` times faster in the recording (waiting for a build, a slow run). */
  async lapse(speed, work) {
    const from = Date.now() / 1000;
    const result = await work();
    this.marks.push({ from, to: Date.now() / 1000, speed });
    return result;
  }

  /** A PNG of the page (or of `clip`: {x, y, width, height}) without the pointer and the caption. */
  async shot(file, { clip, overlays = false } = {}) {
    if (!overlays) await this.eval(`for (const id of ['cap-pointer', 'cap-caption', 'cap-ring']) { const e = document.getElementById(id); if (e) e.style.visibility = 'hidden'; }`);
    await sleep(120);
    const { data } = await this.send('Page.captureScreenshot', { format: 'png', ...(clip ? { clip: { ...clip, scale: 1 } } : {}) });
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, Buffer.from(data, 'base64'));
    if (!overlays) await this.eval(`for (const id of ['cap-pointer', 'cap-caption', 'cap-ring']) { const e = document.getElementById(id); if (e) e.style.visibility = ''; }`);
    return file;
  }

  async startVideo(directory) {
    fs.rmSync(directory, { recursive: true, force: true });
    fs.mkdirSync(directory, { recursive: true });
    this.recording = directory;
    this.frames = [];
    this.marks = [];
    this.captions = [];
    this.on('Page.screencastFrame', (params) => {
      if (!this.recording) return;
      const name = `${String(this.frames.length).padStart(6, '0')}.jpg`;
      fs.writeFileSync(path.join(this.recording, name), Buffer.from(params.data, 'base64'));
      this.frames.push({ name, time: params.metadata.timestamp });
      this.send('Page.screencastFrameAck', { sessionId: params.sessionId }).catch(() => undefined);
    });
    await this.send('Page.startScreencast', { format: 'jpeg', quality: 88, maxWidth: this.size.width, maxHeight: this.size.height, everyNthFrame: 1 });
  }

  /** Stop recording and write an H.264 file. Idle stretches longer than `idle` s are cut to it, except holds.
   *  With `subtitles` the captions are also written as a WebVTT file on the video's time line. */
  async stopVideo(output, { idle = 1.2, fps = 20, crf = 27, subtitles } = {}) {
    await sleep(400);
    await this.send('Page.stopScreencast');
    const directory = this.recording;
    this.recording = null;
    const end = Date.now() / 1000;
    const lines = [];
    const starts = [];                                    // where each frame begins in the finished video
    let total = 0;
    this.frames.forEach((frame, i) => {
      starts.push(total);
      const next = i + 1 < this.frames.length ? this.frames[i + 1].time : end;
      let length = Math.max(0.01, next - frame.time);
      const mark = this.marks.find((m) => frame.time >= m.from - 0.05 && frame.time <= m.to);
      if (mark && mark.speed === 1) length = Math.min(length, mark.to - frame.time + 0.05);   // a hold: kept as it was
      else {
        if (mark) length /= mark.speed;
        length = Math.min(length, idle);
      }
      total += length;
      lines.push(`file '${frame.name}'`, `duration ${length.toFixed(3)}`);
    });
    lines.push(`file '${this.frames.at(-1).name}'`);
    fs.writeFileSync(path.join(directory, 'frames.txt'), lines.join('\n') + '\n');
    fs.mkdirSync(path.dirname(output), { recursive: true });
    const result = spawnSync('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', 'frames.txt',
      '-vf', `fps=${fps},scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p`, '-c:v', 'libx264', '-preset', 'slow', '-crf', String(crf),
      '-movflags', '+faststart', path.resolve(output)], { cwd: directory, encoding: 'utf8' });
    if (result.status !== 0) throw new Error(`ffmpeg failed: ${result.stderr}`);
    if (subtitles) {
      const at = (time) => {                              // recording time to video time
        let i = this.frames.findLastIndex((frame) => frame.time <= time);
        if (i < 0) return 0;
        const next = i + 1 < starts.length ? starts[i + 1] : total;
        return Math.min(next, starts[i] + (time - this.frames[i].time));
      };
      const stamp = (t) => `${String(Math.floor(t / 3600)).padStart(2, '0')}:${String(Math.floor(t / 60) % 60).padStart(2, '0')}:${(t % 60).toFixed(3).padStart(6, '0')}`;
      const cues = this.captions.map((c, i) => ({ from: at(c.time), to: i + 1 < this.captions.length ? at(this.captions[i + 1].time) : total, text: c.text }))
        .filter((c) => c.text && c.to - c.from > 0.2);
      fs.writeFileSync(subtitles, 'WEBVTT\n\n' + cues.map((c) => `${stamp(c.from)} --> ${stamp(c.to)}\n${c.text}\n`).join('\n'));
    }
    return { frames: this.frames.length, seconds: Math.round(total), file: output };
  }
}

/** Start a headless Chrome with one page of the given size. Returns { page, close }. */
export async function launch({ width = 1440, height = 900, port = 9333, scale = 1 } = {}) {
  const profile = fs.mkdtempSync(path.join(process.env.TMPDIR || os.tmpdir(), 'capture-chrome-'));
  const child = spawn(chromeExecutable(), ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
    `--window-size=${width},${height}`, '--no-first-run', '--no-default-browser-check', '--hide-scrollbars', '--mute-audio',
    '--disable-extensions', '--disable-background-timer-throttling', '--disable-renderer-backgrounding',
    `--force-device-scale-factor=${scale}`, 'about:blank'], { stdio: 'ignore' });
  let target;
  for (let i = 0; i < 80 && !target; i++) {
    await sleep(250);
    try { target = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((t) => t.type === 'page'); } catch { /* not up yet */ }
  }
  if (!target) { child.kill(); throw new Error('Chrome did not open its debugging port'); }
  const socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { socket.addEventListener('open', resolve); socket.addEventListener('error', reject); });
  const page = new Page(socket, { width, height });
  await page.send('Page.enable');
  await page.send('Runtime.enable');
  page.dialogs = [];                                    // confirm and alert boxes are accepted, and kept to look at
  page.on('Page.javascriptDialogOpening', (dialog) => { page.dialogs.push(dialog.message); page.send('Page.handleJavaScriptDialog', { accept: true }).catch(() => undefined); });
  await page.send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: scale, mobile: false });
  const close = async () => { socket.close(); child.kill(); await sleep(300); fs.rmSync(profile, { recursive: true, force: true }); };
  return { page, close };
}

export { sleep };
