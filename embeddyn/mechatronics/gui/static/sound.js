// The Speaker and Microphone cards: samples between the run (gui/sound.py) and the browser's loudspeakers and
// microphone. One player per signal, whatever shows it; it lives on when the cards are rebuilt.
import { api, emit, on, state } from './store.js';

const ENDED = ['done', 'stopped', 'error'];
const LEAD = 0.18;            // seconds of sound kept ready: less stutters, more lags behind the picture
export const players = new Map();    // signal -> Player
let context = null;

export function audioContext() {
  if (!context) {
    context = new (window.AudioContext || window.webkitAudioContext)();
    for (const type of ['pointerdown', 'keydown']) window.addEventListener(type, () => context.state === 'suspended' && context.resume(), true);
  }
  return context;
}

const running = (session) => session && !ENDED.includes(session.status);

const PLAYS = ['speaker', 'microphone_view'];             // the parts that give a signal to hear; a speaker's volume comes first
export function speakerNode(signal) {
  return state.graph?.nodes.filter((n) => PLAYS.includes(n.part)).sort((a, b) => PLAYS.indexOf(a.part) - PLAYS.indexOf(b.part)).find((n) => n.ports[0]?.signal === signal);
}

class Player {
  constructor(signal) {
    this.signal = signal;
    this.reset(null);
    this.poll();
  }
  reset(session) {
    this.session = session; this.next = -1; this.end = 0; this.rate = 1; this.peak = 0; this.error = ''; this.gaps = 0;
    this.wave = new Float32Array(1024);
    this.heard = [];          // [wall time, samples] of the last answers: how fast the run makes sound
  }
  volume() {
    const s = speakerNode(this.signal)?.settings;
    return !s || s.muted ? 0 : Number(s.volume ?? 0.5);
  }
  async poll() {
    if (!speakerNode(this.signal)) { players.delete(this.signal); return; }
    const session = state.session;
    if (session?.session !== this.session) this.reset(session?.session ?? null);
    let wait = 60;
    if (running(session)) {
      try {
        const gain = Number(speakerNode(this.signal).settings.gain ?? 1);
        const answer = await fetch(`/api/audio?session=${encodeURIComponent(session.session)}&signal=${encodeURIComponent(this.signal)}&from=${this.next}&gain=${gain}`);
        if (!answer.ok) throw new Error((await answer.json().catch(() => ({}))).error || answer.statusText);
        const samples = new Int16Array(await answer.arrayBuffer());
        const first = Number(answer.headers.get('X-First-Sample'));
        this.error = '';
        if (session.session === this.session) this.play(samples, first, Number(answer.headers.get('X-Sample-Rate')));
      } catch (error) { this.error = error.message; wait = 500; }
    } else { this.peak = 0; wait = 200; }
    setTimeout(() => this.poll(), wait);
  }
  play(samples, first, sampleRate) {
    this.next = first + samples.length;
    this.sampled = sampleRate;
    if (!samples.length) return;
    const data = Float32Array.from(samples, (v) => v / 32768);
    this.peak = data.reduce((m, v) => Math.max(m, Math.abs(v)), 0);
    const keep = Math.min(data.length, this.wave.length);
    this.wave.copyWithin(0, keep); this.wave.set(data.subarray(data.length - keep), this.wave.length - keep);
    const wall = performance.now() / 1000;
    this.heard.push([wall, samples.length / sampleRate]);
    while (this.heard.length > 2 && wall - this.heard[0][0] > 1.5) this.heard.shift();
    const span = wall - this.heard[0][0], made = this.heard.slice(1).reduce((sum, x) => sum + x[1], 0);
    const speed = span > 0.5 ? made / span : 1;
    const ctx = audioContext();
    if (ctx.state !== 'running') return;
    const now = ctx.currentTime;
    if (this.end < now) { this.end = now + LEAD; this.gaps++; }  // start, or the run fell behind: gather a little again
    if (this.end > now + 2.5 * LEAD) return;              // too far ahead (a burst at the start or after a pause): drop
    // A run slower than real time plays slower, in one piece, rather than in shreds; small drifts are taken up too.
    const trim = Math.min(1.01, Math.max(0.99, 1 + 0.05 * (this.end - now - LEAD)));    // 1 % is not heard as a wrong note
    const rate = speed < 0.95 ? Math.max(0.4, speed * 0.99) : trim;
    this.rate = rate;
    const buffer = ctx.createBuffer(1, data.length, sampleRate);
    buffer.copyToChannel(data, 0);
    const source = ctx.createBufferSource(), gain = ctx.createGain();
    source.buffer = buffer; source.playbackRate.value = rate; gain.gain.value = this.volume();
    source.connect(gain).connect(ctx.destination);
    source.start(this.end);
    this.end += data.length / sampleRate / rate;
  }
}

export { listen as listenTo };
function listen() {
  for (const node of state.graph?.nodes || []) {
    const signal = PLAYS.includes(node.part) && node.ports[0]?.signal;
    if (signal && !players.has(signal)) players.set(signal, new Player(signal));
  }
}
on('graph-changed', listen);

const element = (tag, props = {}, ...children) => {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children);
  return e;
};

export function speakerCard(node, header, setting) {
  listen();
  const s = node.settings, canvas = element('canvas');
  const mute = element('button', { title: 'Mute or unmute' });
  const volume = element('input', { type: 'range', min: 0, max: 1, step: 0.01, value: s.volume ?? 0.5, title: 'Volume' });
  const save = element('button', { textContent: 'Save WAV', title: 'Everything the speaker has played in this run' });
  const status = element('div', { className: 'note' });
  mute.onclick = () => { audioContext().resume(); setting(node, 'muted', !s.muted); };
  volume.oninput = () => { audioContext().resume(); s.volume = Number(volume.value); s.muted = false; state.dirty = true; };
  save.onclick = () => {
    if (!state.session || !node.ports[0].signal) return emit('error', new Error('Run the simulation first: there is no sound yet'));
    element('a', { href: `/api/audio.wav?session=${encodeURIComponent(state.session.session)}&signal=${encodeURIComponent(node.ports[0].signal)}&gain=${s.gain ?? 1}`, download: 'speaker.wav' }).click();
  };
  const root = element('div', { className: 'card' }, header(node, save),
    element('div', { className: 'control' }, element('div', { className: 'sound-row' }, mute, volume), canvas, status));
  canvas.className = 'sound-wave';
  return { root, draw: () => {
    const signal = node.ports[0].signal, player = players.get(signal);
    mute.textContent = s.muted ? '🔇' : '🔊';
    mute.setAttribute('aria-label', s.muted ? 'Unmute' : 'Mute');
    if (document.activeElement !== volume) volume.value = s.volume ?? 0.5;
    if (!signal) status.textContent = 'wire a signal to A';
    else if (player?.error) status.textContent = player.error;
    else if (!running(state.session)) status.textContent = `plays ${signal} while the simulation runs`;
    else if (!context || context.state !== 'running') status.textContent = 'the browser is silent until you click somewhere';
    else status.textContent = player && player.rate < 0.94 ? `the run is slower than real time: sound at ${Math.round(player.rate * 100)} %` : `playing ${signal}`;
    wave(canvas, player && running(state.session) ? player.wave : null);
  } };
}

function wave(canvas, samples) {
  const w = canvas.width = canvas.clientWidth || 200, h = canvas.height = canvas.clientHeight || 50, ctx = canvas.getContext('2d');
  ctx.strokeStyle = '#3fd0ff'; ctx.lineWidth = 1.2; ctx.beginPath();
  if (!samples) { ctx.moveTo(0, h / 2); ctx.lineTo(w, h / 2); ctx.stroke(); return; }
  const top = Math.max(0.1, samples.reduce((m, v) => Math.max(m, Math.abs(v)), 0));
  for (let x = 0; x < w; x++) ctx.lineTo(x, h / 2 - (samples[Math.floor((x / w) * samples.length)] / top) * (h / 2 - 2));
  ctx.stroke();
}

// microphone -----------------------------------------------------------------------------------------------------
const ears = { stream: null, users: new Set(), rate: 16000, peak: 0, wait: null };
const COLLECTOR = `registerProcessor('collector', class extends AudioWorkletProcessor {
  constructor() { super(); this.parts = []; this.count = 0; }
  process(inputs) {
    const x = inputs[0][0];
    if (x) { this.parts.push(x.slice()); this.count += x.length; }
    if (this.count >= sampleRate * 0.04) {
      const all = new Float32Array(this.count); let at = 0;
      for (const p of this.parts) { all.set(p, at); at += p.length; }
      this.port.postMessage(all, [all.buffer]); this.parts = []; this.count = 0;
    }
    return true;
  } });`;

async function openMicrophone() {
  if (ears.stream) return;
  if (!navigator.mediaDevices?.getUserMedia) throw new Error('this browser gives no microphone here: open the Lab at http://localhost');
  const ctx = audioContext();
  await ctx.resume();
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: false, autoGainControl: false } });
  const url = URL.createObjectURL(new Blob([COLLECTOR], { type: 'text/javascript' }));
  await ctx.audioWorklet.addModule(url);
  URL.revokeObjectURL(url);
  const input = ctx.createMediaStreamSource(stream), worklet = new AudioWorkletNode(ctx, 'collector', { numberOfOutputs: 0 });
  worklet.port.onmessage = (e) => heard(e.data, ctx.sampleRate);
  input.connect(worklet);
  ears.stream = stream; ears.input = input; ears.worklet = worklet;
}

function closeMicrophone() {
  ears.stream?.getTracks().forEach((t) => t.stop());
  ears.input?.disconnect();
  if (ears.worklet) ears.worklet.port.onmessage = null;
  ears.stream = ears.input = ears.worklet = null;
  ears.peak = 0;
}

function heard(samples, rate) {
  ears.peak = samples.reduce((m, v) => Math.max(m, Math.abs(v)), 0);
  if (!running(state.session)) return;
  const pcm = new Int16Array(samples.length);
  samples.forEach((v, i) => { pcm[i] = Math.max(-32767, Math.min(32767, v * 32767)); });
  const bytes = new Uint8Array(pcm.buffer);
  let text = '';
  for (const b of bytes) text += String.fromCharCode(b);
  for (const id of ears.users) {
    const node = state.graph.nodes.find((n) => n.id === id);
    if (!node) { ears.users.delete(id); continue; }
    if (node.ports[0].signal) api('microphone', { session: state.session.session, signal: node.ports[0].signal, pcm: btoa(text), rate }).catch(() => {});
  }
  if (!ears.users.size) closeMicrophone();
}

const SOURCES = { live: 'your microphone', tone: 'tone', noise: 'noise', file: 'WAV file', silence: 'silence' };

export function microphoneCard(node, header) {
  const s = node.settings, status = element('div', { className: 'note' }), level = element('div', { className: 'sound-level' }, element('i'));
  const push = () => {
    state.dirty = true;
    const { mode, frequency, amplitude, gain, path } = s;
    if (running(state.session) && node.ports[0].signal) {
      api('microphone', { session: state.session.session, signal: node.ports[0].signal, settings: { mode, frequency, amplitude, gain, path } })
        .catch((error) => emit('error', error));
    }
  };
  const mode = element('select', { title: 'What the microphone hears' }, ...Object.entries(SOURCES).map(([value, label]) =>
    element('option', { value, textContent: label, selected: value === (s.mode || 'live') })));
  const listenButton = element('button');
  const number = (key, label, min, max, step) => element('label', { className: 'note' }, `${label} `,
    element('input', { type: 'number', value: s[key] ?? 1, min, max, step, style: 'width:72px', onchange: (e) => { s[key] = Number(e.target.value); push(); } }));
  const frequency = number('frequency', 'Hz', 20, 8000, 10), amplitude = number('amplitude', 'level', 0, 1, 0.05), gain = number('gain', 'gain', 0, 100, 0.1);
  const path = element('input', { placeholder: 'file.wav, beside the project', value: s.path || '', onchange: (e) => { s.path = e.target.value; push(); } });
  Object.assign(path.dataset, { browse: 'file', base: 'project', ext: '.wav' });
  const show = () => {
    const m = s.mode || 'live';
    listenButton.hidden = m !== 'live'; frequency.hidden = m !== 'tone'; amplitude.hidden = m !== 'tone' && m !== 'noise'; path.hidden = m !== 'file';
  };
  mode.onchange = () => { s.mode = mode.value; if (s.mode !== 'live') stop(); show(); if (s.mode !== 'file' || s.path) push(); };
  const stop = () => { ears.users.delete(node.id); if (!ears.users.size) closeMicrophone(); };
  listenButton.onclick = async () => {
    if (ears.users.has(node.id)) return stop();
    try { await openMicrophone(); ears.users.add(node.id); push(); } catch (error) { emit('error', new Error(`Microphone: ${error.message}`)); }
  };
  const root = element('div', { className: 'card' }, header(node, mode),
    element('div', { className: 'control' }, element('div', { className: 'sound-row' }, listenButton, frequency, amplitude, path, gain), level, status));
  show();
  return { root, draw: () => {
    const live = ears.users.has(node.id) && ears.stream, signal = node.ports[0].signal;
    listenButton.textContent = live ? 'Stop listening' : 'Listen';
    const loud = (s.mode || 'live') === 'live' ? (live ? ears.peak * (s.gain ?? 1) : 0) : running(state.session) && s.mode !== 'silence' ? (s.mode === 'file' ? 0.5 : s.amplitude) * (s.gain ?? 1) : 0;
    level.firstChild.style.width = `${Math.min(100, loud * 100)}%`;
    status.textContent = (s.mode || 'live') === 'live' && !live ? 'press Listen to let the simulation hear your microphone' : `drives ${signal}`;
  } };
}
