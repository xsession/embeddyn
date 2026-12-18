"""Scripted screen recorder for the embeddyn Lab: a WebDriver session, an overlay (cursor, captions, cards),
frames with nominal durations, and narration clips placed on the same timeline."""
import json, math, os, shutil, subprocess, time, wave
from pathlib import Path

from wd import Session

OVERLAY = r"""
if (!document.getElementById('tv-root')) {
  const root = document.createElement('div'); root.id = 'tv-root';
  root.innerHTML = `
  <style>
   ::selection{background:transparent!important;color:inherit!important}
   #tv-root{position:fixed;inset:0;pointer-events:none;z-index:2147483647;font-family:'Noto Sans','DejaVu Sans',sans-serif}
   #tv-cursor{position:fixed;left:0;top:0;width:26px;height:26px;transform:translate(-3px,-2px);filter:drop-shadow(0 1px 2px #000a)}
   #tv-ring{position:fixed;width:34px;height:34px;margin:-17px 0 0 -17px;border:3px solid #ffb02e;border-radius:50%;opacity:0}
   #tv-cap{position:fixed;left:50%;bottom:72px;transform:translateX(-50%);max-width:1240px;background:#0d1117ee;color:#f2f2f2;
     border:1px solid #ffb02e66;border-radius:10px;padding:10px 20px;font-size:21px;line-height:1.35;text-align:center;
     box-shadow:0 6px 24px #000a;display:none}
   #tv-cap b{color:#ffcf73}
   #tv-chip{position:fixed;right:330px;top:4px;background:#ffb02e;color:#111;font-weight:700;border-radius:6px;padding:4px 12px;
     font-size:15px;display:none;box-shadow:0 3px 12px #0008}
   #tv-card{position:fixed;inset:0;background:radial-gradient(ellipse at 30% 20%,#23324a,#0b0f16 70%);color:#eee;display:none;
     flex-direction:column;justify-content:center;padding:0 130px}
   #tv-card h1{font-size:56px;margin:0 0 18px;color:#ffcf73;font-weight:700} #tv-card h2{font-size:28px;margin:0 0 26px;font-weight:400;color:#cfd8e3}
   #tv-card li{font-size:25px;margin:9px 0;color:#e6e6e6} #tv-card .k{color:#ffb02e;font-weight:700}
   #tv-term{position:fixed;left:110px;right:110px;top:90px;bottom:120px;background:#0c0c0c;border-radius:10px;display:none;
     box-shadow:0 10px 40px #000c;border:1px solid #333;overflow:hidden}
   #tv-term .bar{height:30px;background:#2b2b2b;display:flex;align-items:center;padding-left:12px;gap:7px;color:#aaa;font-size:14px}
   #tv-term .bar i{width:12px;height:12px;border-radius:50%;display:inline-block}
   #tv-term pre{margin:0;padding:14px 18px;font:17px/1.45 'DejaVu Sans Mono',monospace;color:#d8d8d8;white-space:pre-wrap;
     height:calc(100% - 58px);overflow:hidden}
   #tv-term .p{color:#7ee787} #tv-term .c{color:#79c0ff} #tv-term .d{color:#8b949e}
   #tv-hl{position:fixed;border:3px solid #ffb02e;border-radius:8px;box-shadow:0 0 0 9999px #0007;display:none;transition:none}
  </style>
  <div id="tv-hl"></div>
  <div id="tv-card"></div>
  <div id="tv-term"><div class="bar"><i style="background:#ff5f57"></i><i style="background:#febc2e"></i><i style="background:#28c840"></i>
    <span id="tv-term-title" style="margin-left:10px">bash</span></div><pre id="tv-term-text"></pre></div>
  <div id="tv-chip"></div>
  <div id="tv-cap"></div>
  <div id="tv-ring"></div>
  <svg id="tv-cursor" viewBox="0 0 24 24"><path d="M3 2l7.5 19 2.6-7.6L21 10.8z" fill="#fff" stroke="#111" stroke-width="1.4" stroke-linejoin="round"/></svg>`;
  document.documentElement.appendChild(root);
  window.__tv = {x: 800, y: 450};
}
"""


class Voice:
    """The narrator: Piper (a neural text-to-speech voice) or espeak-ng.

    EMBEDDYN_TTS=piper|espeak picks the engine; by default it is Piper when the piper program (EMBEDDYN_PIPER, else
    `piper` on PATH) and a voice (EMBEDDYN_PIPER_VOICE, an .onnx file with its .onnx.json beside it) are found, else
    espeak-ng. EMBEDDYN_PIPER_SPEED scales Piper's pace (1.0 is the voice's own; 1.1 is ten percent faster)."""

    def __init__(self, engine=None, espeak_voice="en-gb-x-rp", espeak_speed=158):
        self.espeak_voice, self.espeak_speed = espeak_voice, espeak_speed
        self.piper = os.environ.get("EMBEDDYN_PIPER") or shutil.which("piper") or ""
        self.model = os.environ.get("EMBEDDYN_PIPER_VOICE", "")
        self.pace = float(os.environ.get("EMBEDDYN_PIPER_SPEED") or 1.0)
        found = bool(self.piper and self.model and os.path.isfile(self.piper) and os.path.isfile(self.model))
        self.engine = (engine or os.environ.get("EMBEDDYN_TTS") or ("piper" if found else "espeak")).lower()
        if self.engine == "piper" and not found:
            raise RuntimeError("Piper narration needs EMBEDDYN_PIPER (the piper program) and EMBEDDYN_PIPER_VOICE "
                               "(an .onnx voice); EMBEDDYN_TTS=espeak uses espeak-ng instead")
        if self.engine not in ("piper", "espeak"):
            raise RuntimeError(f"EMBEDDYN_TTS={self.engine}: piper or espeak")

    def __str__(self):
        return f"piper ({os.path.basename(self.model)})" if self.engine == "piper" else f"espeak-ng ({self.espeak_voice})"

    def speak(self, text, wav):
        """Write `text` spoken as a mono 16-bit WAV file."""
        if self.engine == "piper":
            subprocess.run([self.piper, "--model", self.model, "--output_file", str(wav),
                            "--length_scale", f"{1.0 / self.pace:.3f}", "--sentence_silence", "0.25"],
                           input=text.encode(), check=True, capture_output=True)
        else:
            subprocess.run(["espeak-ng", "-v", self.espeak_voice, "-s", str(self.espeak_speed), "-w", str(wav), text],
                           check=True)


class Recorder:
    def __init__(self, out, width=1600, height=900, fps=20, voice="en-gb-x-rp", speed=158, dry=False, tts=None):
        self.dry = dry
        self.out = Path(out)
        (self.out / "frames").mkdir(parents=True, exist_ok=True)
        (self.out / "voice").mkdir(parents=True, exist_ok=True)
        self.w, self.h, self.fps = width, height, fps
        self.step = 1.0 / fps
        self.frames = []          # (path, duration)
        self.t = 0.0              # video time
        self.clips = []           # (start, wav, text)
        self.voice_until = 0.0
        self.voice = Voice(tts, voice, speed)             # voice/speed: espeak-ng's, when that is the engine
        self.respell = None                               # text -> text as the voice should say it (part numbers...)
        self.chapters = []        # (start, title)
        self.s = Session(width=width, height=height)
        sid = Path(os.environ.get("TUTVID_DIR", "/dev/shm/embeddyn-tutvid")) / "sid"   # reset.sh closes it
        sid.parent.mkdir(parents=True, exist_ok=True)
        sid.write_text(self.s.id)
        self.cx, self.cy = width / 2, height / 2

    # ---- page and overlay -------------------------------------------------------------------------------------
    def open(self, url):
        self.s.get(url)
        self.overlay()

    def overlay(self):
        self.s.js(OVERLAY)
        self.s.js("const c=document.getElementById('tv-cursor'); c.style.left=arguments[0]+'px'; c.style.top=arguments[1]+'px';",
                  self.cx, self.cy)

    def js(self, script, *args):
        return self.s.js(script, *args)

    def wait_for(self, script, timeout=30, *args):
        end = time.time() + timeout
        while time.time() < end:
            v = self.s.js(script, *args)
            if v:
                return v
            time.sleep(0.1)
        raise TimeoutError(script)

    # ---- frames ------------------------------------------------------------------------------------------------
    def snap(self, duration=None):
        duration = self.step if duration is None else duration
        if self.dry:
            self.t += duration
            return
        path = self.out / "frames" / f"{len(self.frames):06d}.png"
        path.write_bytes(self.s.screenshot())
        self.frames.append([str(path), duration])
        self.t += duration

    def hold(self, seconds):
        """A still: one frame shown for `seconds` (the page does not change meanwhile)."""
        self.snap(seconds)

    def live(self, seconds, every=None):
        """Record a changing page in real time for `seconds` (simulation running)."""
        every = every or self.step
        if self.dry:
            time.sleep(seconds)
            self.t += seconds
            return
        end = time.time() + seconds
        while time.time() < end:
            t0 = time.time()
            self.snap(0)
            spent = time.time() - t0
            if spent < every:
                time.sleep(every - spent)
            self.frames[-1][1] = time.time() - t0
            self.t += self.frames[-1][1]

    def pad_to_voice(self, extra=0.4):
        """Make the video last until the current narration has finished."""
        if self.voice_until + extra > self.t:
            self.hold(self.voice_until + extra - self.t)

    # ---- narration and captions -----------------------------------------------------------------------------
    def say(self, text, caption=None, wait=False):
        """Caption on screen and a narration clip from now; `wait` holds the picture until it ends."""
        self.pad_to_voice(0.15)                       # never overlap two clips
        caption = text if caption is None else caption
        self.s.js("const c=document.getElementById('tv-cap'); c.innerHTML=arguments[0]; c.style.display=arguments[0]?'block':'none';",
                  caption)
        spoken = text.replace("<b>", "").replace("</b>", "").replace("&gt;", ">").replace("▸", ",")
        wav = self.out / "voice" / f"{len(self.clips):03d}.wav"
        if self.dry:
            self.clips.append((self.t, "", caption))
            return
        self.voice.speak(self.respell(spoken) if self.respell else spoken, wav)
        with wave.open(str(wav)) as w:
            length = w.getnframes() / w.getframerate()
        self.clips.append((self.t, str(wav), caption))
        self.voice_until = self.t + length
        if wait:
            self.pad_to_voice()

    def caption(self, html):
        self.s.js("const c=document.getElementById('tv-cap'); c.innerHTML=arguments[0]; c.style.display=arguments[0]?'block':'none';",
                  html)

    def chapter(self, title):
        self.pad_to_voice(0.2)
        self.s.js("getSelection().removeAllRanges()")
        self.chapters.append((self.t, title))
        self.s.js("const c=document.getElementById('tv-chip'); c.textContent=arguments[0]; c.style.display=arguments[0]?'block':'none';",
                  title)

    def card(self, html):
        self.s.js("const c=document.getElementById('tv-card'); c.innerHTML=arguments[0]; c.style.display=arguments[0]?'flex':'none';", html)

    def highlight(self, rect=None, pad=6):
        if rect is None:
            self.s.js("document.getElementById('tv-hl').style.display='none'")
            return
        x, y, w, h = rect
        self.s.js("""const e=document.getElementById('tv-hl'); Object.assign(e.style,{display:'block',left:(arguments[0])+'px',
          top:arguments[1]+'px',width:arguments[2]+'px',height:arguments[3]+'px'})""", x - pad, y - pad, w + 2 * pad, h + 2 * pad)

    # ---- terminal card ----------------------------------------------------------------------------------------
    def terminal(self, show=True, title="bash"):
        self.s.js("document.getElementById('tv-term').style.display=arguments[0]?'block':'none';"
                  "document.getElementById('tv-term-title').textContent=arguments[1]; if(arguments[0]) document.getElementById('tv-term-text').innerHTML='';",
                  show, title)

    def term_type(self, command, prompt="~/embeddyn$ ", cps=22):
        esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.s.js("document.getElementById('tv-term-text').insertAdjacentHTML('beforeend', `<span class=p>${arguments[0]}</span>`)", esc(prompt))
        chunk = max(1, round(cps * self.step))
        for i in range(0, len(command), chunk):
            self.s.js("document.getElementById('tv-term-text').insertAdjacentHTML('beforeend', `<span class=c>${arguments[0]}</span>`)",
                      esc(command[i:i + chunk]))
            self.snap()
        self.s.js("document.getElementById('tv-term-text').insertAdjacentText('beforeend', '\\n')")
        self.snap(0.25)

    def term_out(self, text, lines_per_frame=3, cls=""):
        esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        lines = text.rstrip("\n").split("\n")
        for i in range(0, len(lines), lines_per_frame):
            block = "\n".join(lines[i:i + lines_per_frame]) + "\n"
            self.s.js("const t=document.getElementById('tv-term-text'); t.insertAdjacentHTML('beforeend', arguments[0]); t.scrollTop=t.scrollHeight;",
                      f"<span class='{cls}'>{esc(block)}</span>" if cls else esc(block))
            self.snap(0.08)

    # ---- pointer ----------------------------------------------------------------------------------------------
    def _cursor(self, x, y):
        self.s.js("const c=document.getElementById('tv-cursor'); c.style.left=arguments[0]+'px'; c.style.top=arguments[1]+'px';", x, y)

    def move(self, x, y, seconds=None, buttons_down=False):
        x, y = round(x), round(y)
        dist = math.hypot(x - self.cx, y - self.cy)
        seconds = seconds if seconds is not None else min(1.0, 0.25 + dist / 1400)
        n = 1 if self.dry else max(1, round(seconds * self.fps))
        x0, y0 = self.cx, self.cy
        for i in range(1, n + 1):
            k = i / n
            k = k * k * (3 - 2 * k)                 # ease in-out
            px, py = round(x0 + (x - x0) * k), round(y0 + (y - y0) * k)
            self.s.actions([{"type": "pointerMove", "duration": 0, "origin": "viewport", "x": px, "y": py}])
            self._cursor(px, py)
            self.snap()
        self.cx, self.cy = x, y

    def _ring(self):
        self.s.js("const r=document.getElementById('tv-ring'); Object.assign(r.style,{left:arguments[0]+'px',top:arguments[1]+'px',opacity:1});",
                  self.cx, self.cy)

    def _unring(self):
        self.s.js("document.getElementById('tv-ring').style.opacity=0")

    def click(self, x=None, y=None, double=False, settle=0.35):
        if x is not None:
            self.move(x, y)
        presses = 2 if double else 1
        steps = []
        for _ in range(presses):
            steps += [{"type": "pointerDown", "button": 0}, {"type": "pointerUp", "button": 0}]
        self._ring()
        self.snap(0.12)
        self.s.actions(steps)
        self._unring()
        self.hold_live(settle)

    def drag(self, x, y, seconds=0.8):
        self.s.actions([{"type": "pointerDown", "button": 0}])
        self._ring()
        self.snap(0.1)
        self.move(x, y, seconds)
        self.s.actions([{"type": "pointerUp", "button": 0}])
        self._unring()
        self.hold_live(0.3)

    def hold_live(self, seconds):
        """Let the page react, record what it shows after `seconds` (a still)."""
        time.sleep(min(seconds, 0.3 if self.dry else 1.5))
        self.snap(seconds)

    def type(self, text, cps=16, clear=False):
        if clear:
            focus = self.s.js("const a=document.activeElement; if(a && (a.tagName==='INPUT' || a.tagName==='TEXTAREA')) { a.select(); return 'field'; }"
                              "return a ? a.tagName : null;")
            if focus in ("field", "IFRAME"):            # a field here, or one inside the configurator's frame
                ctrl_a = [{"type": "keyDown", "value": ""}, {"type": "keyDown", "value": "a"},
                          {"type": "keyUp", "value": "a"}, {"type": "keyUp", "value": ""}]
                self.s.actions(([] if focus == "field" else ctrl_a)
                               + [{"type": "keyDown", "value": ""}, {"type": "keyUp", "value": ""}], kind="key")
        chunk = max(1, len(text)) if self.dry else max(1, round(cps * self.step))
        for i in range(0, len(text), chunk):
            steps = []
            for ch in text[i:i + chunk]:
                ch = "\ue007" if ch == "\n" else ch
                steps += [{"type": "keyDown", "value": ch}, {"type": "keyUp", "value": ch}]
            self.s.actions(steps, kind="key")
            self.snap()

    def key(self, value):
        self.s.actions([{"type": "keyDown", "value": value}, {"type": "keyUp", "value": value}], kind="key")

    # ---- locating ---------------------------------------------------------------------------------------------
    def rect(self, css, index=0):
        r = self.s.js("""const e=[...document.querySelectorAll(arguments[0])][arguments[1]]; if(!e) return null;
            e.scrollIntoView({block:'nearest'}); const r=e.getBoundingClientRect(); return [r.x,r.y,r.width,r.height]""", css, index)
        if r is None:
            raise LookupError(css)
        return r

    def center(self, css, index=0):
        x, y, w, h = self.rect(css, index)
        return x + w / 2, y + h / 2

    def click_el(self, css, index=0, double=False, settle=0.35):
        self.click(*self.center(css, index), double=double, settle=settle)

    def click_text(self, css, text, settle=0.35, double=False):
        r = self.s.js("""const e=[...document.querySelectorAll(arguments[0])].find(e=>e.textContent.trim().includes(arguments[1]));
            if(!e) return null; e.scrollIntoView({block:'nearest'}); const r=e.getBoundingClientRect(); return [r.x+r.width/2,r.y+r.height/2]""",
                      css, text)
        if r is None:
            raise LookupError(f"{css} {text}")
        self.click(*r, settle=settle, double=double)

    # ---- output -----------------------------------------------------------------------------------------------
    def save_timeline(self):
        self.pad_to_voice()
        (self.out / "timeline.json").write_text(json.dumps({"frames": self.frames, "clips": self.clips,
                                                            "chapters": self.chapters, "fps": self.fps,
                                                            "size": [self.w, self.h]}))
