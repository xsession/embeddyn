"""Stills and short clips of every Lab tab, for docs/lab/ and docs/tools/.

Run it against a Lab in the sandbox (tools/tutorial_video/sandbox.sh with lab.sh, see capture_workspaces.py), so that
no folder of this computer shows:

    python tools/docs/capture_tour.py http://127.0.0.1:8790 [--only design,states] [--out docs/images/lab] [--list]

Every click, drag and key is a real one, sent through WebDriver; a drawn pointer shows where. A scene (one function
below) writes PNG stills, and GIF clips made of screenshots with their real durations (ffmpeg). A scene that fails
leaves the others, and the pictures it would have replaced.

GECKODRIVER_URL uses a geckodriver that runs already (a snap one cannot be stopped by the script that started it);
without it capture_lab.browser() starts one. Nothing here touches a real board: no scene connects a probe, arms
hardware or programs a chip.
"""
from __future__ import annotations

import argparse
import base64
import os
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from contextlib import contextmanager, suppress
from pathlib import Path

from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from capture_lab import ROOT, browser, wait

EXAMPLES = "/home/demo/embeddyn/examples/mechatronics"
WIDTH, HEIGHT = 1600, 980
POINTER = """
let p = document.getElementById('doc-pointer');
if (!p) {
  p = document.createElement('div'); p.id = 'doc-pointer';
  p.innerHTML = '<svg width="26" height="30" viewBox="0 0 26 30"><path d="M3 2 L3 23 L8.5 18 L12.5 27 L16.5 25.2 L12.6 16.6 L20 16 Z" fill="#fff" stroke="#111" stroke-width="1.6"/></svg><i></i>';
  p.style.cssText = 'position:fixed;z-index:2147483647;pointer-events:none;left:0;top:0;margin:-2px 0 0 -3px';
  p.querySelector('i').style.cssText = 'position:absolute;left:-13px;top:-13px;width:32px;height:32px;border-radius:50%;border:3px solid #e3a12f;opacity:0';
  document.documentElement.append(p);
}
p.style.left = arguments[0] + 'px'; p.style.top = arguments[1] + 'px';
p.querySelector('i').style.opacity = arguments[2] ? 1 : 0;"""
FIND = """
const [what, nth] = arguments, all = [];
const seen = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
if (what.startsWith('text=')) {
  const t = what.slice(5);
  const list = [...document.querySelectorAll('button,a,summary,label,[role=button],[role=tab],[role=menuitem],[role=option],li,td,th,h1,h2,h3,b,span,div,text')].filter(seen);
  const own = (e) => (e.textContent || '').trim();
  all.push(...list.filter((e) => own(e) === t)); if (!all.length) all.push(...list.filter((e) => own(e).startsWith(t) && own(e).length < t.length + 40));
} else if (what.startsWith('text~')) {
  const t = what.slice(5);
  all.push(...[...document.querySelectorAll('button,a,label,[role=option],li,tr,div,span,b')].filter(seen).filter((e) => e.textContent.includes(t)).sort((a, b) => a.textContent.length - b.textContent.length));
} else all.push(...[...document.querySelectorAll(what)].filter(seen));
return all[nth < 0 ? all.length + nth : nth] || null;"""


PRIVATE = r"""const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
for (let n = w.nextNode(); n; n = w.nextNode()) {
  const hidden = n.nodeValue.replace(/\bSN[ :]+(SN:)?\w+/g, 'SN 000000').replace(/\b(?=[0-9A-F]*\d)[0-9A-F]{12,}\b/g, '000000000000').replace(/\/media\/[^\s,;]+/g, '/data');
  if (hidden !== n.nodeValue) n.nodeValue = hidden;
}"""


class Tour:
    def __init__(self, driver, url: str, out: Path):
        self.d, self.url, self.out = driver, url.rstrip("/"), out
        self.at, self.frames, self.clip = (WIDTH / 2, HEIGHT / 2), [], None

    # -- where we are ------------------------------------------------------------------------------------------
    def open(self, project: str = "") -> None:
        """A fresh page, with a project of examples/mechatronics (or a path in the sandbox) when one is named."""
        self.outside()
        self.d.get("about:blank")
        path = project if project.startswith("/") or not project else f"{EXAMPLES}/{project}"
        self.d.get(self.url + (f"/#open={path}" if path else "/"))
        wait(self.d, "return !!document.querySelector('button[data-ws=\"control\"]')", what="the Lab")
        if path:
            stem = Path(path).stem
            wait(self.d, f"return document.body.innerText.includes({stem!r}) || document.getElementById('project-name').textContent.length > 12", what=project)
        time.sleep(1.5)
        self.click('button[data-ws="design"]')          # the Lab opens where it was left
        time.sleep(0.5)

    def tab(self, ws: str, settle: float = 1.5) -> None:
        self.outside()
        self.click(f'button[data-ws="{ws}"]')
        time.sleep(settle)

    def inside(self, ws: str, ready: str = "document.body.innerText.trim().length > 40", timeout: float = 60) -> None:
        """Into the frame of a tab (another program's page)."""
        self.outside()
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.d.switch_to.default_content()
            frames = [f for f in self.d.find_elements(By.CSS_SELECTOR, f"#ws-{ws} iframe") if f.is_displayed()]
            if frames and frames[0].get_attribute("src") not in (None, "", "about:blank"):
                self.frames = [frames[0]]
                self.d.switch_to.frame(frames[0])
                try:
                    if self.d.execute_script(f"return !!({ready})"):
                        time.sleep(1.5)
                        return
                except Exception:  # still loading
                    pass
            time.sleep(0.4)
        raise TimeoutError(f"the page in {ws}")

    def outside(self) -> None:
        self.d.switch_to.default_content()
        self.frames = []

    def deeper(self) -> None:
        """Into the visible frame of the page we are in."""
        frame = next(f for f in self.d.find_elements(By.CSS_SELECTOR, "iframe") if f.is_displayed())
        self.frames.append(frame)
        self.d.switch_to.frame(frame)

    def back(self) -> None:
        """Into the frames again, after a look at the outer page."""
        self.d.switch_to.default_content()
        for frame in self.frames:
            self.d.switch_to.frame(frame)

    def js(self, code: str, *args):
        return self.d.execute_script(code, *args)

    def until(self, condition: str, timeout: float = 60, what: str = "") -> None:
        """Wait for a JS expression; the clip goes on meanwhile."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.js(f"return !!({condition})"):
                return
            if self.clip is None:
                time.sleep(0.25)
            else:
                self.snap()
        raise TimeoutError(what or condition)

    # -- the pointer -------------------------------------------------------------------------------------------
    def find(self, what: str, nth: int = 0, timeout: float = 15):
        end = time.monotonic() + timeout
        while True:
            e = self.js(FIND, what, nth)
            if e:
                return e
            if time.monotonic() > end:
                raise LookupError(f"nothing on the page for {what!r}")
            time.sleep(0.25)

    def middle(self, what, nth: int = 0, fx: float = 0.5, fy: float = 0.5) -> tuple[float, float]:
        if isinstance(what, tuple):
            return what
        e = self.find(what, nth) if isinstance(what, str) else what
        return tuple(self.js("arguments[0].scrollIntoView({block:'nearest',inline:'nearest'});const r=arguments[0].getBoundingClientRect();"
                             "return [r.left+r.width*arguments[1], r.top+r.height*arguments[2]]", e, fx, fy))

    def offset(self) -> tuple[float, float]:
        self.d.switch_to.default_content()
        x = y = 0.0
        for frame in self.frames:
            r = self.js("const r=arguments[0].getBoundingClientRect(); return [r.left, r.top]", frame)
            x, y = x + r[0], y + r[1]
            self.d.switch_to.frame(frame)
        return x, y

    def point(self, x: float, y: float, down: bool = False) -> None:
        """Draw the pointer at a place of the current page."""
        ox, oy = self.offset()
        self.d.switch_to.default_content()
        self.js(POINTER, x + ox, y + oy, down)
        self.back()
        self.at = (x + ox, y + oy)

    def glide(self, x: float, y: float) -> None:
        if self.clip is None:
            return
        ox, oy = self.offset()
        x0, y0 = self.at[0] - ox, self.at[1] - oy
        for i in range(1, 6):
            k = i / 5
            k = k * k * (3 - 2 * k)
            self.point(x0 + (x - x0) * k, y0 + (y - y0) * k)
            self.snap(0.05)

    def _mouse(self) -> ActionChains:
        return ActionChains(self.d, duration=60)

    def click(self, what, nth: int = 0, *, double: bool = False, right: bool = False, settle: float = 0.5, timeout: float = 15) -> None:
        x, y = self.middle(self.find(what, nth, timeout) if isinstance(what, str) else what)
        self.glide(x, y)
        a = self._mouse()
        a.w3c_actions.pointer_action.move_to_location(int(x), int(y))
        getattr(a.w3c_actions.pointer_action, "double_click" if double else "context_click" if right else "click")()
        a.perform()
        if self.clip is not None:
            self.point(x, y, True)
            self.snap(0.15)
            self.point(x, y)
        self.hold(settle)

    def hover(self, what, nth: int = 0, settle: float = 0.4) -> None:
        x, y = self.middle(what, nth)
        self.glide(x, y)
        a = self._mouse()
        a.w3c_actions.pointer_action.move_to_location(int(x), int(y))
        a.perform()
        self.hold(settle)

    def drag(self, start, end, steps: int = 8, settle: float = 0.4) -> None:
        (x0, y0), (x1, y1) = self.middle(start), self.middle(end)
        self.glide(x0, y0)
        a = self._mouse()
        a.w3c_actions.pointer_action.move_to_location(int(x0), int(y0))
        a.w3c_actions.pointer_action.pointer_down()
        a.w3c_actions.perform()
        for i in range(1, steps + 1):
            x, y = x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps
            a = self._mouse()
            a.w3c_actions.pointer_action.move_to_location(int(x), int(y))
            a.w3c_actions.perform()
            if self.clip is not None:
                self.point(x, y, True)
                self.snap(0.08)
        a = self._mouse()
        a.w3c_actions.pointer_action.pointer_up()
        a.w3c_actions.perform()
        if self.clip is not None:
            self.point(x1, y1)
        self.hold(settle)

    def slide(self, what, share: float, nth: int = 0, steps: int = 8) -> None:
        """Drag the thumb of a range input to a share (0…1) of its way."""
        e = self.find(what, nth)
        now = self.js("const e=arguments[0]; e.scrollIntoView({block:'nearest'}); return (e.value-(e.min||0))/((e.max||100)-(e.min||0))", e)
        r = self.js("const r=arguments[0].getBoundingClientRect(); return [r.left+8, r.top+r.height/2, r.width-16]", e)
        self.drag((r[0] + r[2] * now, r[1]), (r[0] + r[2] * share, r[1]), steps)

    def type(self, what, text: str, clear: bool = True, enter: bool = False, nth: int = 0) -> None:
        self.click(what, nth, settle=0.1)
        if clear:
            ActionChains(self.d).key_down(Keys.CONTROL).send_keys("a").key_up(Keys.CONTROL).perform()
        for part in ([text[i:i + 3] for i in range(0, len(text), 3)] if self.clip is not None else [text]):
            ActionChains(self.d).send_keys(part).perform()
            self.hold(0.05)
        if enter:
            ActionChains(self.d).send_keys(Keys.ENTER).perform()
        self.hold(0.4)

    def key(self, *keys: str, settle: float = 0.4) -> None:
        a = ActionChains(self.d)
        for k in keys[:-1]:
            a.key_down(k)
        a.send_keys(keys[-1])
        for k in reversed(keys[:-1]):
            a.key_up(k)
        a.perform()
        self.hold(settle)

    def choose(self, what: str, value: str, nth: int = 0) -> None:
        """An entry of a list, by the text it shows (or starts with), or by its value."""
        e = self.find(what, nth)
        if self.clip is not None:
            self.glide(*self.middle(e))
        ok = self.js("""const [e, v] = arguments; const o = [...e.options];
            const hit = o.find((x) => x.value === v) || o.find((x) => x.text.trim() === v) || o.find((x) => x.text.trim().startsWith(v)) || o.find((x) => x.text.includes(v));
            if (!hit) return false; e.value = hit.value;
            e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); return true;""", e, value)
        if not ok:
            raise LookupError(f"{what}: no entry {value!r}")
        self.hold(0.6)

    # -- pictures ----------------------------------------------------------------------------------------------
    def shot(self) -> bytes:
        """The whole window, also when we are in a frame."""
        return base64.b64decode(self.d.get_screenshot_as_base64())

    def snap(self, seconds: float | None = None) -> None:
        frames, folder, speed = self.clip
        now = time.monotonic()
        path = Path(folder) / f"{len(frames):05d}.png"
        path.write_bytes(self.shot())
        frames.append([path, now, seconds])

    def hold(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        if self.clip is None:
            time.sleep(seconds)
            return
        self.snap()
        while time.monotonic() < end:
            self.snap()

    def still(self, name: str, area=None, pad: int = 0, full: bool = False) -> Path:
        """Write a PNG: the window, or one part of it (a selector of the outer page, or x, y, width, height).
        ``full`` keeps every colour (3-D views); else 256 of them, a third of the size."""
        from io import BytesIO

        from PIL import Image
        self.outside_pointer()
        self.js(PRIVATE)                              # serial numbers of the probes and instruments on this computer, its mount points
        image = Image.open(BytesIO(self.shot())).convert("RGB")
        if area:
            image = image.crop(self.box(area, pad))
        path = self.out / f"{name}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        (image if full else image.quantize(256, dither=Image.Dither.NONE)).save(path, optimize=True)
        print("wrote", path.name, image.size, path.stat().st_size // 1024, "KB", flush=True)
        return path

    def box(self, area, pad: int = 0) -> tuple[int, int, int, int]:
        if isinstance(area, str):
            self.d.switch_to.default_content()
            r = self.js("const r=arguments[0].getBoundingClientRect(); return [r.left,r.top,r.width,r.height]", self.find(area))
            self.back()
        else:
            r = area
        x, y, w, h = r
        return max(0, int(x - pad)), max(0, int(y - pad)), min(WIDTH, int(x + w + pad)), min(HEIGHT, int(y + h + pad))

    def outside_pointer(self) -> None:
        """Take the drawn pointer off the page."""
        self.d.switch_to.default_content()
        self.js("document.getElementById('doc-pointer')?.remove()")
        self.back()

    @contextmanager
    def record(self, name: str, area=None, width: int = 1000, speed: float = 1.0, longest: float = 0.5):
        """A GIF of what happens in the block. ``speed`` plays it faster; no picture stands longer than ``longest``
        (but the last one)."""
        box = self.box(area) if area else (0, 0, WIDTH, HEIGHT)
        with tempfile.TemporaryDirectory(prefix="tour-", dir=os.environ.get("TOUR_TMP")) as folder:
            frames: list = []
            self.clip = (frames, folder, speed)
            try:
                self.snap()
                yield
                self.snap()
            finally:
                self.clip = None
                self.outside_pointer()
            lines = []
            for i, (path, at, fixed) in enumerate(frames):
                length = fixed if fixed else (frames[i + 1][1] - at if i + 1 < len(frames) else 1.6)
                last = i + 1 == len(frames)
                lines += [f"file '{path}'", f"duration {max(0.04, (length if last else min(length, longest)) / (1 if last else speed)):.3f}"]
            lines.append(f"file '{frames[-1][0]}'")
            listing = Path(folder) / "list.txt"
            listing.write_text("\n".join(lines))
            out = self.out / f"{name}.gif"
            out.parent.mkdir(parents=True, exist_ok=True)
            x0, y0, x1, y1 = box
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing), "-filter_complex",
                            f"[0:v]crop={x1 - x0}:{y1 - y0}:{x0}:{y0},fps=8,scale='min({width},iw)':-2:flags=lanczos,split[a][b];"
                            "[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle",
                            "-loop", "0", str(out)], check=True)
            print("wrote", out.name, len(frames), "pictures", out.stat().st_size // 1024, "KB", flush=True)


SCENES: dict = {}


def scene(function):
    SCENES[function.__name__.replace("_", "-")] = function
    return function


def run_project(t: Tour, timeout: float = 120) -> None:
    t.click("#btn-run")
    ended = "['done','stopped','error'].some((s) => document.getElementById('sim-status').textContent.toLowerCase().includes(s))"
    with suppress(TimeoutError):                       # the last run's "done" is still there for a moment
        t.until(f"!{ended}", 5)
    t.until("['done','stopped','error'].some((s) => document.getElementById('sim-status').textContent.toLowerCase().includes(s))", timeout, "the run to end")
    t.hold(1)


# SCENES
@scene
def design(t):
    """The RC-servo bench: schematic, run, instruments, split view, metrics, runs, checks."""
    t.open("rc-servo-lab.yaml")
    t.click("#btn-fit")
    t.still("../lab-schematic")
    run_project(t)
    t.still("../lab-instruments")
    t.click('#view-tabs button[data-view="split"]')
    t.hold(1.5)
    t.still("../lab-split")
    t.click('#dock-tabs button[data-dock="metrics"]')
    t.still("../lab-metrics")
    t.click('#dock-tabs button[data-dock="runs"]')
    t.hold(1)
    t.still("design-runs")
    t.open("rc-servo-lab.yaml")
    t.click("#btn-fit")
    with t.record("design-run"):
        t.click("#btn-run")
        t.hold(1.2)
        t.slide('#dock input[type=range]:not(#timeline)', 0.8) if t.js("return document.querySelectorAll('#dock input[type=range]').length > 1") else None
        t.until("/done|stopped|error/i.test(document.getElementById('sim-status').textContent)", 60)
        t.click('#view-tabs button[data-view="split"]')
        t.hold(1)
        t.click("#btn-replay")
        t.hold(5)


@scene
def design_views(t):
    t.open("mujoco-arm.yaml")
    run_project(t, 180)
    t.click('#view-tabs button[data-view="scene"]')
    t.hold(1.5)
    t.still("../lab-3d-arm", full=True)
    t.open("mujoco-arm-firmware.yaml")
    t.click('#view-tabs button[data-view="schematic"]')
    t.click("#btn-fit")
    t.still("../lab-arm-firmware-schematic")


@scene
def arduino_scene(t):
    """Parts of the catalog as bodies; tools/docs/arduino-parts.yaml, copied into the sandbox's home."""
    t.open("/home/demo/embeddyn-tutorial/arduino-parts.yaml")
    t.click('#view-tabs button[data-view="scene"]')
    t.hold(3)
    t.still("../lab-arduino-scene", full=True)


@scene
def launcher(t):
    t.open("rc-servo-lab.yaml")
    t.click("#act-all")
    t.hold(0.6)
    t.still("all-workspaces")
    t.key(Keys.ESCAPE)
    t.click("#btn-search")
    ActionChains(t.d).send_keys("oscillo").perform()
    t.hold(1.2)
    t.still("search")


@scene
def circuit(t):
    """An ngspice circuit on the breadboard and as a drawing, run and measured."""
    t.open("dc-motor-mosfet.yaml")
    t.click('#view-tabs button[data-view="breadboard"]')
    t.hold(2.5)
    t.still("design-breadboard")
    t.click("#bb-3d")
    t.hold(3)
    t.still("../lab-breadboard-3d", full=True)
    t.click('#view-tabs button[data-view="circuit"]')
    t.hold(2.5)
    t.still("design-circuit")


@scene
def analyzer(t):
    t.open("serial-link.yaml")
    run_project(t, 180)
    t.click('#dock-tabs button[data-dock="analyzer"]')
    t.hold(1.5)
    t.still("design-analyzer")


@scene
def catalog(t):
    t.open()
    t.tab("catalog", 2)
    t.still("../lab-catalog")
    with t.record("catalog-find"):
        t.type("#componentSearch", "temperature")
        t.choose("#componentKind", "sensor")
        t.choose("#componentBus", "i2c")
        t.click(".catalog-table tbody tr", 2)
        t.hold(1.5)
    t.still("catalog-sensor")
    t.choose("#componentBus", t.js("return document.getElementById('componentBus').options[0].value"))
    t.choose("#componentKind", "devboard")
    t.type("#componentSearch", "uno r3")
    t.click(".catalog-table tbody tr")
    t.hold(4)
    t.still("../lab-arduino-catalog", full=True)


@scene
def builder(t):
    t.open()
    t.tab("builder", 2)
    t.still("../lab-add-component")


@scene
def emulation(t):
    """The RC-servo firmware alone in Renode: a session, its console, the Monitor on it, and its logs."""
    t.open()
    t.tab("emulation", 1)
    for f in ("firmware/rc-servo-l476.elf", "renode/stm32l476-servo.repl"):
        t.d.find_element(By.ID, "sessionUpload").send_keys(str(ROOT / "examples/mechatronics" / f))
        t.hold(1.5)
    t.type("#sessionGdb", "3339")
    t.click("#startSession")
    t.hold(4)
    with t.record("emulation-console"):
        t.click("text=Console")
        t.until("document.getElementById('consoleOutput').textContent.length > 40", 60)
        t.until("document.getElementById('consoleOutput').textContent.includes('System bus created') || document.getElementById('consoleOutput').textContent.length > 1200", 40)
        t.click('[data-monitor="pause"]', settle=2)
        t.click('[data-monitor="sysbus.cpu PC"]', settle=3)
        t.click('[data-monitor="peripherals"]', settle=3)
        t.type("#consoleInput", "machine GetTimeSourceInfo", enter=True)
        t.click('[data-monitor="start"]')
        t.hold(1)
    t.still("../lab-emulation")
    t.tab("monitor", 2)
    t.type("#ws-monitor input[placeholder^='name of a variable']", "tm.")
    t.hold(1.5)
    t.still("monitor-watch-find")


@scene
def monitor(t):
    """Three channels that a program posts to a session (here: from this page, a point every 0.1 s)."""
    t.open()
    t.tab("monitor", 2)
    session = t.js("return document.getElementById('monitorSession').value || [...document.getElementById('monitorSession').options].map((o) => o.value).filter(Boolean)[0]")
    running = t.js("return [...document.getElementById('monitorSession').options].find((o) => o.text.startsWith('running'))?.value || ''")
    session = running or session
    t.choose("#monitorSession", session)
    t.js("""const id = arguments[0]; let k = 0, speed = 0;
        const step = () => { k += 1; const s = k / 10, want = s % 12 < 6 ? 8 : 4; speed += (want - speed) * 0.09;
          return [['speed', speed + 0.15 * Math.sin(k)], ['current', 0.6 + Math.abs(want - speed) * 1.4 + 0.1 * Math.cos(k * 1.7)], ['temperature', 24 - 3 * Math.exp(-s / 20)]]; };
        const send = (points) => fetch(`/api/studio/sessions/${id}/telemetry`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ points }) });
        const past = [], now = Date.now() / 1000;                       // the 40 s before this one, then a point every 0.1 s
        for (let i = 400; i > 0; i--) for (const [channel, value] of step()) past.push({ channel, value, timestamp: now - i / 10 });
        send(past);
        window.docTimer = setInterval(() => send(step().map(([channel, value]) => ({ channel, value }))), 100);""", session)
    t.hold(4)
    t.choose("#plotMode", "Time plot")
    with t.record("monitor-live", longest=0.3):
        t.hold(3)
        t.click("text=a lane each")
        t.hold(3)
        t.click("#pausePlot")
        t.drag((900, 300), (1250, 300))
        t.hold(1.2)
    t.still("monitor-hold")
    t.click("#pausePlot")                             # live again
    t.hold(4)
    t.still("../lab-monitor")
    for mode in ("Spectrum", "Histogram", "Scope"):
        with suppress(LookupError):
            t.choose("#plotMode", mode)
            t.hold(2.5)
            t.still("monitor-" + mode.lower())
    t.js("clearInterval(window.docTimer)")


@scene
def power(t):
    t.open("dc-motor-full.yaml")
    t.tab("power", 1)
    t.click("#pw-start")
    t.until("/done|stopped|error/i.test(document.getElementById('sim-status').textContent)", 120)
    t.hold(1.5)
    t.still("power-motor")


@scene
def hall(t):
    t.open()
    t.tab("hall", 1)
    t.click("#hl-ready2")
    t.hold(1.5)
    t.click("#hl-run")
    t.until("document.getElementById('hl-stop').hidden && document.getElementById('hl-answer').innerText.length > 200", 180)
    t.hold(1)
    t.still("../lab-hall")
    for name in ("Machines", "Tools", "What if", "Hour by hour"):
        t.click(f"#hl-tabs button:nth-child({2 + ('Machines', 'Tools', 'What if', 'Hour by hour').index(name)})")
        t.hold(1)
        t.still("hall-" + name.lower().replace(" ", "-") if name != "Hour by hour" else "../lab-hall-hours")
    with t.record("hall-play", area="#hl-floor", width=1000, longest=0.25):
        t.click("#hl-play")
        t.hold(14)


@scene
def fan(t):
    t.open()
    t.tab("fan", 1.5)
    if t.js("return document.getElementById('fn-pick').options.length < 2"):
        t.click("#fn-new")
        t.hold(1)
        t.click("text=Begin", -1)
    else:
        t.choose("#fn-pick", "Quieter blower")
    t.hold(4)
    if t.js("return document.querySelectorAll('#fn-tree button.fn-row').length < 3"):
        t.click("#fn-singles")
        t.hold(3)
    t.still("fan-cut", full=True)
    t.click("#fn-solid")
    t.hold(2.5)
    with t.record("fan-shapes", width=900):
        for k in (2, 5, 8, 10):
            t.click("#fn-tree button.fn-row", k)
            t.hold(1.6)
        t.drag((760, 300), (980, 360), steps=12)
        t.hold(1)
    t.click("#fn-tabs button:nth-child(4)")
    t.hold(1)
    t.still("fan-search")


@scene
def hardware(t):
    t.open("rc-servo-lab.yaml")
    t.tab("realparts", 2)
    t.js(MASK)
    t.still("hardware-tab")


MASK = """const w = document.createTreeWalker(document.getElementById('ws-realparts'), NodeFilter.SHOW_TEXT);
for (let n = w.nextNode(); n; n = w.nextNode()) n.nodeValue = n.nodeValue.replace(/\\b[0-9A-F]{16,}\\b/g, '(serial number)');"""


@scene
def leds(t):
    t.open("neopixel-ring-uno.yaml")
    t.tab("leds", 2)
    with t.record("leds-effects", width=900, longest=0.2):
        for effect in ("Comet", "Colour wipe", "Flames"):
            t.click(f"#led-effects button:nth-child({t.js(EFFECT, effect)})")
            t.hold(2.2)
    t.still("../lab-leds")


EFFECT = "return 1 + [...document.querySelectorAll('#led-effects button')].findIndex((b) => b.textContent.startsWith(arguments[0]))"


@scene
def control(t):
    t.open()
    t.tab("control", 3)
    t.choose("#ct-design", "Heater, PID")
    t.hold(2)
    with t.record("control-tune"):
        t.hold(0.8)
        t.choose("#ws-control select:has(option[value=aggressive])", "IMC, aggressive")
        t.hold(2)
    t.still("control-pid")
    t.choose("#ct-design", "DC motor speed, LQI")
    t.hold(3)
    t.still("../lab-control")
    t.click("#ct-code")
    t.hold(1)
    t.still("control-code")


@scene
def settings(t):
    t.open()
    t.tab("settings", 1.5)
    t.still("../lab-settings")


@scene
def firmware(t):
    t.open()
    t.tab("firmware", 1)
    t.d.find_element(By.ID, "firmwareUpload").send_keys(str(ROOT / "examples/mechatronics/firmware/freertos-tasks-l476.elf"))
    t.click("#uploadFirmware")
    t.until("document.getElementById('firmwareProgress').textContent.includes('Stored as')")
    t.click("#analyzeFirmware")
    t.until("document.getElementById('firmwareProgress').textContent.startsWith('Analysis')", 90)
    t.hold(4)
    t.still("../lab-firmware")
    for tab in t.js("return [...document.querySelectorAll('[data-report]')].map((b) => b.dataset.report)"):
        if tab in ("map", "symbols", "chip", "disassembly"):
            t.click(f'[data-report="{tab}"]')
            t.hold(1.2)
            t.until("!document.querySelector('#ws-firmware').innerText.includes('Reading the register')", 60)
            t.still(f"firmware-{tab}")


@scene
def sdr(t):
    """The simulated band only: a radio that is plugged in stays untouched."""
    t.open()
    t.tab("sdr", 1)
    t.inside("sdr", "document.getElementById('source')", 90)
    t.choose("#source", "Simulated band")
    t.js("const e = [...document.querySelectorAll('*')].find((e) => !e.children.length && /firmware 20/.test(e.textContent)); if (e) e.textContent = 'simulated band'")
    t.hold(1)
    with t.record("sdr-receive", speed=1.0, longest=0.3):
        t.click("#start")
        t.hold(6)
        t.click("text=Sweep")
        t.hold(1)
        t.click("text=Peaks")
        t.hold(2)
    t.still("../lab-sdr", full=True)
    t.click("#stop")
    t.outside()
    t.click("text=FlowLab")
    t.hold(5)
    t.still("sdr-flowlab")


@scene
def bench(t):
    """A run of a test profile on the simulated meter, taken into Runs, and the bench's other pages."""
    t.open("dc-motor.yaml")
    run_project(t)
    t.tab("bench", 1)
    t.inside("bench", "document.body.innerText.includes('HIL Dashboard')", 90)
    t.hold(2)
    t.deeper()
    t.type("#profile-input", "data/profiles/sleep_current.json")
    t.key(Keys.TAB)
    t.hold(1)
    with t.record("bench-run", speed=2, longest=0.4):
        t.click("#btn-start")
        t.hold(13)
    t.still("../lab-bench")
    t.outside()
    with suppress(LookupError):
        t.click("text=To Runs…")
        t.hold(1.5)
        t.still("bench-to-runs")
        t.key(Keys.ESCAPE)
    for page in ("CSV Plotter", "FlowLab", "CAN Bus", "Interfaces"):
        t.inside("bench")
        t.click(f"text~{page}")
        t.hold(3)
        t.still("bench-" + page.lower().replace(" ", "-"))


@scene
def states(t):
    """The toaster oven: drawing and linear chart, simulated by clicks, its code, and followed in a run."""
    t.open("oven-states-l476.yaml")
    t.tab("states", 1)
    t.inside("states", "document.getElementById('file-name')")
    t.click("text=Open")
    t.click("text=/home/demo/embeddyn/examples/mechatronics/statecharts")
    t.hold(0.8)
    t.click("text=oven.html")
    t.hold(1.5)
    t.still("states-edit")
    t.click("text=Simulate")
    t.hold(2)
    t.click("#tab-run button.primary")
    t.until("/heating|off|closed/i.test(document.getElementById('tab-run').innerText) && !document.querySelector('#tab-run button.primary')?.textContent.includes('Start')", 20)
    with t.record("states-simulate"):
        t.hold(0.8)
        for event in ("TOAST", "DOOR_OPEN", "DOOR_CLOSE", "BAKE", "STOP"):
            button = t.js("return [...document.querySelectorAll('#tab-run button')].find((b) => b.textContent.trim().startsWith(arguments[0])) || null", event)
            if button is None:
                print("no button", event, t.js("return document.getElementById('tab-run').innerText")[:300])
                break
            t.click(button, settle=1.4)
    t.still("states-simulate")
    t.click("text=Code")
    t.hold(1)
    t.still("states-code")
    t.outside()
    t.click("#btn-run")
    t.click("text=Follow the run")
    t.hold(12)
    t.still("../lab-states")


@scene
def hdl(t):
    t.open()
    t.tab("hdl", 1)
    t.inside("hdl", "document.body.innerText.includes('demo_soc')", 90)
    t.hold(2)
    t.still("../lab-hdl")
    for page in ("Memory", "Pins", "HDL"):
        t.click(f"text={page}")
        t.hold(1.5)
        t.still("hdl-" + page.lower())
    t.click("text=Simulation")
    t.hold(1)
    with t.record("hdl-simulate", speed=2):
        t.click("text=Compile and run")
        t.hold(8)
    t.still("hdl-simulation")


@scene
def loader(t):
    """Pages only: nothing is searched for on USB and nothing is written."""
    t.open()
    t.tab("loader", 1)
    t.inside("loader", "document.body.innerText.includes('Bitstream')", 60)
    t.type("input[placeholder*='basys3']", "arty_a7_35t")
    t.key(Keys.ENTER)
    t.type("input[placeholder^='Path to a file']", "/home/demo/projects/blinky/blinky.bit")
    t.click("text=Write to flash")
    t.still("../lab-loader")
    for page in ("Hardware", "Flash", "Diagnostics", "XVC + MCU", "Catalogs"):
        t.click(f"text={page}")
        t.hold(1.2)
        t.still("loader-" + page.lower().replace(" + ", "-"))


@scene
def probe(t):
    """Pages only: no probe is connected. The serial numbers of the probes found on USB are hidden."""
    t.open()
    t.tab("probe", 1)
    t.inside("probe", "document.body.innerText.includes('Getting started')", 60)
    t.hold(1)
    t.still("../lab-probe")
    for page in ("Session Setup", "Memory", "Registers", "Crash", "Flash", "Debug", "RTT & Trace", "Peripherals"):
        t.click(f"text={page}")
        t.hold(1.5)
        t.js("""const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
            for (let n = w.nextNode(); n; n = w.nextNode()) n.nodeValue = n.nodeValue.replace(/\\bSN \\w+/g, 'SN 000000').replace(/\\b(?=\\w*\\d)[0-9A-F]{12,}\\b/g, '000000');""")
        t.still("probe-" + page.lower().replace(" & ", "-").replace(" ", "-"))


@scene
def pins(t):
    """Peripherals switched on and off: their pins fill on the package, a clash is shown."""
    t.open()
    t.tab("pins", 1)
    t.inside("pins", "document.getElementById('boardSelect')", 60)
    t.choose("#boardSelect", "STM32L476 - LQFP64")
    t.hold(2.5)
    switch = """const chip = [...document.querySelectorAll('.periph-signal-chip')].filter((e) => e.textContent.trim() === arguments[0])[0];
        let e = chip; while (e && !e.querySelector('input[type=checkbox], [class*=toggle], [class*=switch]')) e = e.parentElement;
        const s = [...e.querySelectorAll('input[type=checkbox], [class*=toggle], [class*=switch]')].find((x) => x.getBoundingClientRect().width > 0);
        s.scrollIntoView({block: 'center'}); return s;"""
    chip = """return [...document.querySelectorAll('.periph-signal-chip')].filter((e) => e.textContent.trim() === arguments[0])[arguments[1]];"""
    pad = """const all = [...document.querySelectorAll('.chip-svg text')], e = all.find((x) => x.textContent.trim() === arguments[0]), r = e.getBoundingClientRect();
        const c = document.querySelector('.chip-body').getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
        if (y < c.top) return [x, r.bottom + 15]; if (y > c.bottom) return [x, r.top - 15]; return x < c.left ? [r.right + 15, y] : [r.left - 15, y];"""
    with t.record("pins-assign", longest=0.6):
        t.hold(0.6)
        for signal in ("SCL", "SCK"):                 # I2C 1 and SPI 1 on
            t.click(t.js(switch, signal))
            t.hold(0.6)
        for signal, nth, pin, function in (("SCL", 0, "PB6", "I2C1_SCL"), ("SDA", 0, "PB7", "I2C1_SDA"), ("SCK", 0, "PA5", "SPI1_SCK")):
            t.click(t.js(chip, signal, nth))          # its pads light up on the package
            t.hold(0.6)
            t.click(tuple(t.js(pad, pin)))            # one of them: its functions come at the right
            t.hold(0.6)
            t.click(f"text={function}")
            t.hold(0.8)
    t.still("../lab-pins")
    for page in ("Clock", "Modules", "Board", "Protocols", "CANopen", "NeoPixel"):
        t.click(f"text={page}")
        t.hold(1.5)
        t.still("pins-" + page.lower())


@scene
def harness(t):
    """The wiring of the wired lab as a harness: drawing, bench, assembly."""
    t.open("wired-lab.yaml")
    t.still("wired-lab")
    t.tab("harness", 1)
    t.inside("harness", "document.body.innerText.includes('Explorer')", 90)
    t.outside()
    t.click("text~Harness from the schematic")
    with suppress(LookupError):
        t.click("text=Yes", timeout=8)                # made before: replaced
    t.hold(6)
    t.inside("harness", "document.body.innerText.includes('Explorer')", 30)
    t.still("../lab-harness")
    for page in ("fit", "bench"):
        t.js("""const e = [...document.querySelectorAll('button,[role=tab]')].filter((b) => b.offsetParent && b.textContent.trim().toLowerCase().includes(arguments[0]))[0]; e?.click()""",
             {"fit": "product fit", "bench": "bench"}[page])
        t.hold(3)
        if page == "bench":
            with suppress(LookupError):
                t.click(t.js("return [...document.querySelectorAll('button')].find((b) => b.textContent.trim().startsWith('Put all'))"))
                t.hold(3)
                t.click(t.js("return [...document.querySelectorAll('button')].filter((b) => b.offsetParent && b.textContent.trim() === 'Fit').at(-1)"))
                t.hold(2)
        t.still(f"harness-{page}", full=True)


@scene
def uidesign(t):
    t.open()
    t.tab("uidesign", 1)
    t.inside("uidesign", "document.body.innerText.includes('Palette')", 90)
    t.hold(3)
    t.still("../lab-ui")
    for page in ("Prototype", "Split", "Code", "Simulate", "Lab", "Dev"):
        t.click(f"text={page}")
        t.hold(2)
        t.still("ui-" + page.lower())


@scene
def mechanical(t):
    """The sensor enclosure of SolidCraft's examples/acceptance, made with solidcraft-cli run … --save. Copy it into the designs folder of the sandbox first (~/.local/share/embeddyn/mechanical)."""
    t.open()
    t.tab("mechanical", 6)
    t.click("text=sensor-enclosure")
    t.hold(20)
    t.still("../lab-mechanical", full=True)


@scene
def rf(t):
    t.open()
    t.tab("rf", 1)
    t.click("#rfd-mode button[data-mode=design]")
    t.choose("select:has(option[value=lowpass_1ghz])", "lowpass_1ghz")
    t.hold(3)
    t.still("../lab-rf-design")
    with t.record("../lab-rf-optimise"):
        t.hold(0.5)
        t.click("text=Optimise")
        t.hold(5)
    for page, name in (("Synthesis", "lab/rf-synthesis"), ("Yield", "lab-rf-yield"), ("Layout and files", "lab-rf-layout"), ("Radio system", "lab/rf-system")):
        t.click(f"text={page}")
        t.hold(1)
        if page == "Yield":
            t.click("text=Run", -1)
            t.hold(6)
        if page in ("Synthesis", "Radio system"):
            t.click("#rfd-page .go button.primary" if page == "Synthesis" else "text=Calculate")
            t.hold(5)
        t.still("../" + name)
    t.click("text=Antenna and EMC")
    t.d.find_element(By.ID, "rfUpload").send_keys(str(ROOT / "examples/rf/antenna_fixture.s1p"))
    t.click("#rfStoreAsset")
    t.hold(2)
    t.click("text=Analyze S11")
    t.hold(3)
    t.still("rf-antenna")
    t.click("text=3-D field")
    t.hold(3)
    t.still("rf-field")


@scene
def logs(t):
    t.open()
    t.tab("logs", 2)
    t.still("../lab-logs")
    t.click("#pasteCrash")
    t.hold(1)
    t.click("textarea")
    ActionChains(t.d).send_keys("MEMFAULT? no: BusFault\nCFSR=0x00008200 HFSR=0x40000000 BFAR=0x48000400\nPC=0x08000194 LR=0x080001b1").perform()
    t.hold(0.5)
    t.still("logs-paste")
    for name in ("text=Explain", "button.primary[value=ok]"):
        try:
            t.click(name, -1 if name.startswith("text") else 0)
            break
        except LookupError:
            continue
    t.hold(2)
    t.still("logs-explain")


@scene
def computer(t):
    """Graphs and tests. Not the overview: it names the programs that run on this computer."""
    t.open()
    t.tab("computer", 1)
    t.inside("computer", "document.querySelectorAll('#rail button').length > 3", 60)
    names = t.js("return [...document.querySelectorAll('#rail button')].map((b) => b.title)")
    print("pages:", names)
    for page in ("Sensors", "Graphs", "Tests"):
        if page in names:
            t.click(f'#rail button[title="{page}"]')
            t.hold(6 if page == "Graphs" else 2)
            t.js("""const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
                for (let n = w.nextNode(); n; n = w.nextNode()) n.nodeValue = n.nodeValue.replace(/\\/media\\/\\S+/g, '/data');""")
            t.still("computer-" + page.lower())


@scene
def editors(t):
    """The editors of Add component, each with a ready example."""
    t.open()
    t.tab("builder", 2)
    for name in ("System", "Machine from CAD", "Electrical", "Mechanism", "Actuator", "Thermal", "Equation part", "Instrument", "3-D body", "Board", "Display module", "Emulation"):
        t.click(f"#ws-builder button:has(b), .ps-side button", t.js("return [...document.querySelectorAll('#ws-builder button:has(b), .ps-side button')].filter((e) => e.offsetParent).findIndex((e) => e.textContent.includes(arguments[0]))", name))
        t.hold(2)
        t.still("builder-" + name.lower().replace(" ", "-"))
        with suppress(Exception):
            t.key(Keys.ESCAPE)


@scene
def hdl_build(t):
    """The demo design through Yosys, nextpnr and icepack, and the built image in the emulator."""
    t.open()
    t.tab("hdl", 1)
    t.inside("hdl", "document.body.innerText.includes('demo_soc')", 90)
    t.hold(1)
    t.click("text=Build")
    t.hold(1)
    t.click("text=Start compilation")
    t.hold(3)
    t.until("!document.body.innerText.includes('Compiling')", 150)
    t.hold(1)
    t.still("hdl-build")
    t.click("text=Resource usage")
    t.hold(1)
    t.still("hdl-resources")
    t.click("text=Debug", -1)
    t.hold(1)
    with suppress(LookupError):
        t.click("text=Launch", timeout=2)
    t.hold(25)
    t.still("hdl-debug")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("url", nargs="?", default="http://127.0.0.1:8790")
    parser.add_argument("--only", default="")
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "images" / "lab")
    parser.add_argument("--list", action="store_true")
    a = parser.parse_args()
    if a.list:
        print("\n".join(SCENES))
        return 0
    wanted = [n for n in a.only.split(",") if n] or list(SCENES)
    driver = browser()
    failed = 0
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))   # a time limit: the browser is closed all the same
    try:
        for _ in range(3):                            # the window's size counts its frame: ask for a page of this size
            w, h = driver.execute_script("return [innerWidth, innerHeight]")
            if (w, h) == (WIDTH, HEIGHT):
                break
            size = driver.get_window_size()
            driver.set_window_size(size["width"] + WIDTH - w, size["height"] + HEIGHT - h)
        t = Tour(driver, a.url, a.out)
        for name in wanted:
            started = time.monotonic()
            try:
                SCENES[name](t)
                print(f"-- {name}: {time.monotonic() - started:.0f} s", flush=True)
            except Exception as error:  # noqa: BLE001 - one scene that fails leaves the others
                failed += 1
                where = traceback.extract_tb(error.__traceback__)
                line = next((f.lineno for f in reversed(where) if f.name == SCENES[name].__name__), "?")
                print(f"!! {name} (line {line}): {type(error).__name__}: {str(error).splitlines()[0][:200] if str(error) else ''}", flush=True)
                try:
                    (Path(tempfile.gettempdir()) / f"tour-failed-{name}.png").write_bytes(t.shot())
                except Exception:  # noqa: BLE001
                    pass
            t.clip = None
            try:
                driver.switch_to.alert.accept()
            except Exception:  # noqa: BLE001 - no question open
                pass
    finally:
        driver.quit()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
