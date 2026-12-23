"""embeddyn "zero to hero" video series: five narrated recordings of a real Lab and real commands.

    1  install-and-lab      get embeddyn, start the Lab, the workspaces, the Browse buttons, a demo project
    2  arduino-parts        an Arduino Uno with catalog parts (BME280, SSD1306 OLED, MAX7219 matrix, a fan on an
                            H-bridge), a sketch built with arduino-cli, the run in Renode, instruments
    3  stm32-debug          a bare-metal STM32L476 project on an emulated NUCLEO-L476RG: build, emulation setup,
                            the run in the Lab, breakpoints and watchpoints with GDB on Renode, the VS Code launch
    4  board-scan-to-3d     a board from its Gerbers, placement and assembly PDF: netlist, Import & open, the exact
                            3-D board with its LEDs lit by the emulated firmware
    5  own-board-and-chip   `target find|check`, a board from scratch in the board editor, `sensor new|try`, the run

    python3 zero_to_hero.py OUT --video N [--dry] [--until CHAPTER] [--lab http://127.0.0.1:8771/] [--start]

Everything runs with neutral paths (sandbox.sh: HOME is /home/demo, tools under /home/demo/tools), so the
recording shows no real user or folder name. TUTVID_HOME is that home on disk; TUTVID_TOOLS lists the tool
folders; its `.config/embeddyn/env.sh` gives their paths (see README). `--start` starts the Lab in the sandbox
(and stops it at the end); geckodriver must run (GECKODRIVER_URL). Narration: Piper when EMBEDDYN_PIPER and
EMBEDDYN_PIPER_VOICE are set (rec.Voice), else espeak-ng.
"""
import argparse, json, os, re, shlex, shutil, signal, subprocess, sys, time, urllib.request
from pathlib import Path

from rec import Recorder
from tutorial import Tutorial, esc

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SANDBOX = HERE / "sandbox.sh"
LIM = os.environ.get("TUTVID_LIM", "")               # e.g. a memory-limit wrapper: run heavy commands through it
HOME = Path(os.environ.get("TUTVID_HOME", "/nonexistent"))
WS = HOME / "embeddyn-tutorial"                      # on disk; /home/demo/embeddyn-tutorial in the sandbox
SWS = "/home/demo/embeddyn-tutorial"
ASSETS = HERE / "assets"
PROMPT = "demo@lab:{}$ "

SPOKEN = [  # how the voice should say what the captions write
    (r"\bSTM32L476(RGT6|RG)?\b", "S T M 32 L 4 7 6"), (r"\bSTM32G431(CB)?\b", "S T M 32 G 4 3 1"),
    (r"\bSTM32\b", "S T M 32"), (r"\bSSD1306\b", "S S D 13 0 6"), (r"\bBME280\b", "B M E 2 80"),
    (r"\bMAX7219\b", "max 72 19"), (r"\bL298N\b", "L 2 9 8 N"), (r"\bMAX31875\b", "max 3 18 75"),
    (r"\bATmega328P\b", "A T mega 3 28 P"), (r"\bGerbers?\b", lambda m: "Gurber" + ("s" if m.group(0).endswith("s") else "")),
    (r"\bI2C\b", "I squared C"), (r"\bLQFP-64\b", "L Q F P 64"), (r"\bSWD\b", "S W D"), (r"\bCLI\b", "C L I"),
    (r"\barduino-cli\b", "arduino C L I"), (r"\brpm\b", "R P M"), (r"\bKiCad\b", "key cad"),
    (r"\b(P[A-H])(\d+)\b", lambda m: f"{m.group(1)[0]} {m.group(1)[1]} {m.group(2)}"), (r"\b0x3C\b", "hex 3 C"),
    (r"\b0x76\b", "hex 76"), (r"\b0x48\b", "hex 48"), (r"\.glb\b", " G L B"), (r"\b3-D\b", "3 D"),
    (r"\bdevboards\b", "dev boards"), (r"\./?(\w+)\.sh\b", r"\1 dot S H"), (r"\b(\w+)\.yaml\b", r"\1 dot yaml"),
    (r"\b(\w+)\.elf\b", r"\1 dot elf"), (r"\b(\w+)\.json\b", r"\1 dot json"), (r"\bpos file\b", "placement file"),
    (r"\bGDB\b", "G D B"), (r"\bELF\b", "elf"), (r"\bOLED\b", "oh led"), (r"\bUno\b", "Oono"), (r"\bD(\d+)\b", r"D \1"),
    (r"\bLED(s?)\b", r"L E D\1"), (r"\bTFT\b", "T F T"), (r"\bUSART2\b", "U sart 2"), (r"\bNPN\b", "N P N"),
    (r"\bsensor new\b", "sensor new"), (r"→", " to "), (r"·", ","), (r"\be\.g\.", "for example"),
]


def respell(text):
    for pattern, repl in SPOKEN:
        text = re.sub(pattern, repl, text)
    return text


class ZeroToHero(Tutorial):
    def __init__(self, r, lab):
        super().__init__(r, lab)
        r.respell = respell
        self.lab_proc = None

    # ---- the sandbox and the terminal ---------------------------------------------------------------------------
    def sh(self, cmd, cwd=SWS, timeout=600, env=""):
        """Run `cmd` in the sandbox (HOME=/home/demo, the tools' env.sh loaded); its output as the screen shows it."""
        script = f". ~/.config/embeddyn/env.sh; export PYTHONPATH=/home/demo/embeddyn; {env} cd {cwd} && {{ {cmd} ; }} 2>&1"
        argv = ([LIM] if LIM else []) + [str(SANDBOX), "bash", "-c", script]
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        out = p.stdout + p.stderr
        return out.replace("/home/demo/", "~/").replace("/home/demo", "~")

    def term(self, title="bash"):
        self.r.terminal(True, title)

    def cmd(self, shown, out=None, where="~/embeddyn-tutorial", lines=2, tail=None):
        self.r.term_type(shown, prompt=PROMPT.format(where))
        if out:
            text = out.rstrip("\n")
            if tail:
                text = "\n".join(text.splitlines()[-tail:])
            self.r.term_out(text, lines_per_frame=lines)

    def py(self):
        return "$EMBEDDYN_PYTHON -m embeddyn"

    def say(self, text, caption=None, wait=False):
        self.r.say(text, caption, wait)

    # ---- the Lab ----------------------------------------------------------------------------------------------------
    def start_lab(self, port):
        log = open(Path(os.environ.get("TUTVID_DIR", "/tmp")) / "lab.log", "w")
        argv = ([LIM] if LIM else []) + [str(SANDBOX), str(HERE / "lab.sh"), str(port)]
        self.lab_proc = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        for _ in range(120):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1).read()
                return
            except Exception:
                time.sleep(0.5)
        raise RuntimeError("the Lab did not start")

    def stop_lab(self):
        if self.lab_proc and self.lab_proc.poll() is None:
            os.killpg(self.lab_proc.pid, signal.SIGTERM)
            try:
                self.lab_proc.wait(15)
            except subprocess.TimeoutExpired:
                os.killpg(self.lab_proc.pid, signal.SIGKILL)

    def fresh(self, *names):
        """Remove what an earlier take made in the workspace (only below TUTVID_HOME)."""
        for name in names:
            path = (WS / name).resolve()
            if WS.resolve() in path.parents and path.exists():
                shutil.rmtree(path) if path.is_dir() else path.unlink()

    def reload(self):
        self.r.open(self.lab)
        self.r.wait_for("return !!document.querySelector('#activity [data-ws=design]')", 30)
        time.sleep(1.5)
        # every video starts from an empty project; the take answers "Discard unsaved changes?" itself
        self.r.js("window.confirm = () => true; window.prompt = (q, d) => d || 'demo'; document.getElementById('btn-new').click()")
        time.sleep(1.0)
        self.r.overlay()

    # ---- the file picker --------------------------------------------------------------------------------------------
    def browse(self, css, index=0):
        """Click the Browse… button of the input `css`."""
        p = self.r.js("""const i=[...document.querySelectorAll(arguments[0])][arguments[1]]; if(!i) return null;
            const b=(i.closest('.browse-wrap')||i.parentElement).querySelector('.browse-btn'); if(!b) return null;
            b.scrollIntoView({block:'nearest'}); const r=b.getBoundingClientRect(); return [r.x+r.width/2,r.y+r.height/2]""", css, index)
        if p is None:
            raise LookupError(f"Browse of {css}")
        self.r.click(*p, settle=0.8)
        self.r.wait_for("return !!document.querySelector('.picker .picker-row')", 10)

    def pick(self, name, double=False, settle=0.6):
        self.r.wait_for("return [...document.querySelectorAll('.picker-row .nm')].some(e=>e.textContent.trim().endsWith(arguments[0]))", 10, name)
        self.r.click_text(".picker-row .nm", name, settle=settle, double=double)

    def pick_path(self, path):
        """Type a folder into the picker's path box."""
        box = self.r.center(".picker-bar input")
        self.r.click(*box, settle=0.1)
        self.r.type(path, clear=True)
        self.r.key("")
        self.r.hold_live(0.6)

    def pick_ok(self):
        self.r.click_el(".picker-foot button:last-child", settle=0.8)

    # ---- misc ---------------------------------------------------------------------------------------------------
    def timelapse(self, done, seconds_per_frame=0.4, every=1.5, timeout=600, limit=None):
        end, n = time.time() + timeout, 0
        while time.time() < end:
            self.r.snap(seconds_per_frame)
            n += 1
            if self.r.js(done) or (limit and n >= limit):
                return
            time.sleep(0 if self.r.dry else every)
        raise TimeoutError(done)

    def caption_top(self, on):
        self.r.js("const c=document.getElementById('tv-cap'); c.style.bottom=arguments[0]?'auto':'72px'; c.style.top=arguments[0]?'64px':'auto';", on)

    def chip(self, text):
        self.r.js("const c=document.getElementById('tv-chip'); c.textContent=arguments[0]; c.style.display=arguments[0]?'block':'none';", text)

    def running(self):
        return "return /running/i.test(document.getElementById('sim-status').textContent)"

    def run_lab(self, seconds=None):
        self.r.click_el("#btn-run", settle=0.5)
        self.r.wait_for(self.running(), 120)
        if seconds:
            self.r.live(seconds, every=0.12)

    def stop_run(self):
        if self.r.js(self.running()):
            self.r.click_el("#btn-stop", settle=0.8)
            self.r.wait_for("return !" + self.running()[7:], 60)

    def end_card(self, title, items, next_line, line):
        r = self.r
        r.chapter("")
        r.card(f"<h1>{title}</h1><ul>" + "".join(f"<li>{i}</li>" for i in items) + f"</ul><h2>{next_line}</h2>")
        self.say(line, wait=True)
        r.hold(1.5)

    def title_card(self, title, sub, steps, lines):
        r = self.r
        r.card(f"<h1>{title}</h1><h2>{sub}</h2><ol>" + "".join(f"<li>{s}</li>" for s in steps) + "</ol>")
        r.chapter("")
        for line in lines:
            self.say(line, wait=True)
        r.card("")

    def be_part_field(self, role, value, select=False):
        """A pin or option of the selected part in the board editor."""
        css = f'#be-part [data-role="{role}"]'
        if select:
            self.select(css, value)
        else:
            self.field(css, value, enter=True)

    def be_option(self, label, value, select=False, index=0):
        p = self.r.js("""const want=arguments[0].toLowerCase(); const f=[...document.querySelectorAll('#be-part .be-field')]
              .sort((a,b)=>(b.querySelector('span').textContent.trim().toLowerCase()===want)-(a.querySelector('span').textContent.trim().toLowerCase()===want)).find(f=>f.querySelector('span').textContent.trim().toLowerCase().startsWith(want)); if(!f) return null;
            const i=[...f.querySelectorAll('input,select')][arguments[1]]; i.scrollIntoView({block:'nearest'}); const r=i.getBoundingClientRect();
            return [r.x+r.width/2, r.y+r.height/2, i.tagName]""", label, index)
        if p is None:
            raise LookupError(f"board editor field {label}")
        if select or p[2] == "SELECT":
            self.r.click(p[0], p[1], settle=0.15)
            self.r.js("""const want=arguments[0].toLowerCase(); const f=[...document.querySelectorAll('#be-part .be-field')]
              .sort((a,b)=>(b.querySelector('span').textContent.trim().toLowerCase()===want)-(a.querySelector('span').textContent.trim().toLowerCase()===want)).find(f=>f.querySelector('span').textContent.trim().toLowerCase().startsWith(want)); const s=f.querySelector('select');
              s.value=arguments[1]; s.dispatchEvent(new Event('change',{bubbles:true}))""", label, value)
            self.r.key("")
            self.r.hold_live(0.5)
        else:
            self.r.click(p[0], p[1], settle=0.1)
            self.r.type(value, clear=True)
            self.r.key("")
            self.r.hold_live(0.4)

    def be_board_field(self, label, value, index=0):
        p = self.r.js("""const want=arguments[0].toLowerCase(); const f=[...document.querySelectorAll('#be-board .be-field')]
              .sort((a,b)=>(b.querySelector('span').textContent.trim().toLowerCase()===want)-(a.querySelector('span').textContent.trim().toLowerCase()===want)).find(f=>f.querySelector('span').textContent.trim().toLowerCase().startsWith(want)); if(!f) return null;
            const i=[...f.querySelectorAll('input,select')][arguments[1]]; const r=i.getBoundingClientRect();
            return [r.x+r.width/2, r.y+r.height/2]""", label, index)
        if p is None:
            raise LookupError(f"board field {label}")
        self.r.click(*p, settle=0.1)
        self.r.type(value, clear=True)
        self.r.key("")
        self.r.hold_live(0.5)

    def be_add(self, kind):
        self.r.click_el("#be-add", settle=0.2)
        self.r.js("const s=document.getElementById('be-add'); s.value=arguments[0]; s.dispatchEvent(new Event('change',{bubbles:true}))", kind)
        self.r.key("")
        self.r.hold_live(0.8)

    def be_try(self, timeout=120):
        self.r.click_el("#be-check", settle=0.5)
        self.r.wait_for("return document.getElementById('be-check').textContent.trim()==='Try in Renode'", timeout)
        self.r.hold_live(0.6)

    def board_card(self):
        return self.r.js("return !!document.querySelector('.board-card')")

    def card_button(self, text, card=".board-card"):
        self.r.click_text(f"{card} button", text, settle=1.0)

    def hold_switch(self, word, seconds):
        """Press a push-button card's switch with the mouse for `seconds`, then let go."""
        p = self.r.js("""const c=[...document.querySelectorAll('#instrument-grid .card')].find(c=>c.textContent.includes(arguments[0])
              && c.querySelector('.toggle')); if(!c) return null; const t=c.querySelector('.toggle'); t.scrollIntoView({block:'nearest'});
            const b=t.getBoundingClientRect(); return [b.x+b.width/2,b.y+b.height/2]""", word)
        if not p:
            return False
        self.r.move(*p)
        self.r.js("""const c=[...document.querySelectorAll('#instrument-grid .card')].find(c=>c.textContent.includes(arguments[0])
              && c.querySelector('.toggle')); c.querySelector('.toggle').dispatchEvent(new MouseEvent('mousedown',{bubbles:true}))""", word)
        self.r.live(seconds, every=0.15)
        self.r.js("window.dispatchEvent(new MouseEvent('mouseup',{bubbles:true}))")
        self.r.hold_live(0.3)
        return True

    def show_serial(self):
        """Scroll the instrument dock to the serial monitor card."""
        self.r.js("""const c=[...document.querySelectorAll('#instrument-grid .card')].find(c=>c.querySelector('pre.serial'));
              if(c) c.scrollIntoView({block:'nearest'});""")
        self.r.hold_live(0.4)

    def show_card(self, word):
        """Scroll the instrument dock to the first card whose header names `word`."""
        self.r.js("""const c=[...document.querySelectorAll('#instrument-grid .card')].find(c=>(c.querySelector('header, .card-head, h3, b')||c)
              .textContent.toLowerCase().includes(arguments[0])); if(c) c.scrollIntoView({block:'nearest'});""", word)
        self.r.hold_live(0.5)

    def drag_slider(self, index_from_end, frac0, frac1, seconds=1.2, card_text=None):
        sl = self.r.js("""const all=[...document.querySelectorAll('#instrument-grid .card')].filter(c=>!arguments[1]||c.textContent.includes(arguments[1]))
              .map(c=>c.querySelector('input[type=range]')).filter(Boolean); const e=all[all.length-1-arguments[0]]; if(!e) return null;
            e.scrollIntoView({block:'nearest'}); const b=e.getBoundingClientRect(); return [b.x,b.y,b.width,b.height]""", index_from_end, card_text)
        if not sl:
            return False
        x, y, w, h = sl
        self.r.move(x + w * frac0, y + h / 2)
        self.r.drag(x + w * frac1, y + h / 2, seconds=seconds)
        return True

    # =========================================================================================================
    # 1  install and the Lab
    # =========================================================================================================
    def v1_ch0(self):
        self.reload()
        self.title_card("embeddyn from zero to hero · 1", "Install embeddyn, start the Lab, find your way round",
                        ["Get the code and <span class=k>start the Lab</span> with <span class=k>./run.sh</span>",
                         "A tour of the <span class=k>workspaces</span>",
                         "<span class=k>Browse…</span>: files and folders on the computer the Lab runs on",
                         "Open a <span class=k>demo project</span> and run it"],
                        ["Welcome to embeddyn, from zero to hero. Part one: install embeddyn, start the Lab, take a tour "
                         "of its workspaces, and run a first demo project.",
                         "embeddyn emulates real firmware in Renode, together with the electronics and the mechanics "
                         "around it, in one co-simulation."])

    def v1_ch1(self):
        r = self.r
        r.chapter("1 · Get embeddyn and start the Lab")
        readme = (REPO / "README.md").read_text()
        block = readme[readme.index("## Launch the Lab"):readme.index("## Mechatronic co-simulation")]
        block = "\n".join(l for l in block.splitlines() if not l.startswith("See the [deployment"))
        self.code_card("README.md: launch the Lab", block.strip())
        self.say("The README has the short version. On Linux or macOS, <b>./run.sh</b> sets up a Python environment on "
                 "the first run and starts the Lab; on Windows it is <b>run.bat</b>.", wait=True)
        self.say("The table below it installs embeddyn for your user, the desktop app, the VS Code extension, or the "
                 "Lab as a service.", wait=True)
        self.term("bash: ~/embeddyn")
        self.say("First, get the code with git, with its submodules.")
        self.cmd("git clone --recursive https://github.com/xsession/embeddyn.git", where="~")
        self.cmd("cd embeddyn", where="~")
        r.pad_to_voice()
        self.say("<b>./run.sh --check</b> sets up and checks without starting: Python, git, the virtual environment "
                 "and the tools the Lab needs.")
        out = self.sh("EMBEDDYN_PYTHON= ./run.sh --check", cwd="~/embeddyn")
        self.cmd("./run.sh --check", out, where="~/embeddyn")
        r.pad_to_voice()
        self.say("For everything, Zephyr and the Renode workspace included, there is the bootstrap script with a "
                 "profile: <b>python3 bootstrap.py bootstrap --profile full</b>.", wait=True)
        self.say("Once per computer, tell embeddyn where Renode and the Arm toolchain are. <b>devboards user-env</b> "
                 "finds them and writes <b>~/.config/embeddyn/env.sh</b>; run.sh and every firmware project read it.")
        out = self.sh(f"XDG_CONFIG_HOME=/dev/shm/tutvid/xdg {self.py()}.mechatronics.devboards user-env --renode "
                      "~/tools/renode/renode", cwd="~/embeddyn").replace("/dev/shm/tutvid/xdg", "~/.config")
        self.cmd("python -m embeddyn.mechatronics.devboards user-env --renode ~/tools/renode/renode", out,
                 where="~/embeddyn")
        r.pad_to_voice()
        self.say("Now start the Lab. It opens in your browser; this one runs on port 8771.")
        port = self.lab.rstrip("/").rsplit(":", 1)[-1]
        self.cmd(f"./run.sh --port {port}", f"\n== Checking prerequisites ==\n\n== Starting embeddyn Lab ==\n"
                 f"embeddyn Lab on http://127.0.0.1:{port}/  (Ctrl+C to stop)", where="~/embeddyn")
        r.pad_to_voice()
        r.terminal(False)
        r.snap(0.4)

    def v1_ch2(self):
        r = self.r
        r.chapter("2 · A tour of the workspaces")
        self.say("This is the Lab. The bar on the left switches the workspaces; Alt and a digit does it from the "
                 "keyboard.")
        r.highlight(r.rect("#activity"))
        r.pad_to_voice()
        r.highlight(None)
        self.say("<b>Design</b> is where systems are built: the parts library, the schematic, the inspector on the "
                 "right and the instruments below.")
        for css in ("#library", "#schematic", "#inspector", "#dock"):
            try:
                r.highlight(r.rect(css))
                r.hold(1.0)
            except LookupError:
                pass
        r.pad_to_voice()
        r.highlight(None)
        self.say("The status bar shows the tools the Lab found, Renode, OpenOCD and GDB among them, the size of the "
                 "component catalog and the data folder.")
        r.highlight(r.rect("#statusbar"))
        r.pad_to_voice()
        r.highlight(None)
        tour = [("monitor", "<b>Monitor</b> plots the telemetry of an emulation session: time plots, scope, spectrum."),
                ("rf", "<b>RF and EMC</b>: antenna seeds, openEMS models, S11 and Smith charts, noise spectra."),
                ("firmware", "<b>Firmware RE</b> takes ELF, HEX and UF2 files apart: sections, symbols, strings, disassembly."),
                ("emulation", "<b>Emulation</b> starts and stops Renode, OpenOCD or native sessions with stored firmware."),
                ("catalog", "<b>Catalog</b>: over two thousand components, displays, sensors, actuators and programming targets, with what emulates them."),
                ("builder", "The <b>Component builder</b> makes a part of your own from equations, without writing a model by hand."),
                ("pins", "<b>Pins</b> is the pin configurator: pinouts, devicetree, clocks, and a firmware project from them."),
                ("hdl", "<b>HDL</b> designs FPGA logic; <b>Debug probe</b> and <b>FPGA loader</b> drive real programmers."),
                ("harness", "<b>Harness</b> draws wiring harnesses, <b>Mechanical</b> is 3-D CAD, <b>States</b> edits state machines, <b>UI</b> designs operator panels."),
                ("logs", "<b>Logs</b> collects every session's messages, and <b>Settings</b> has the data folder and the toolchains.")]
        for ws, line in tour:
            self.say(line)
            self.ws(ws)
            if ws == "catalog":
                self.field("#componentSearch", "bme280")
                r.hold_live(1.0)
                try:
                    r.click_el("#componentRows tr[data-index]", settle=1.5)
                except LookupError:
                    pass
            if ws == "hdl":
                r.hold(0.8)
                self.ws("probe")
                r.hold(0.6)
                self.ws("loader")
            if ws == "harness":
                for other in ("mechanical", "states", "uidesign"):
                    r.hold(0.6)
                    self.ws(other)
            if ws == "logs":
                r.hold(0.8)
                self.ws("settings")
            r.pad_to_voice()
        self.ws("design")

    def v1_ch3(self):
        r = self.r
        r.chapter("3 · Browse… for files and folders")
        self.say("Every field that takes a file or a folder has a <b>Browse</b> button. It opens the Lab's own picker, "
                 "which lists the folders of the computer the Lab runs on, so you get a real path, not a copy.")
        self.ws("pins")
        r.js("""for (const id of ['emu-project','emu-elf','emu-pinout']) { const f=document.getElementById(id); f.value='';
              f.dispatchEvent(new Event('input',{bubbles:true})); f.dispatchEvent(new Event('change',{bubbles:true})); }
            let e=document.getElementById('emu-project'); while (e) { e.scrollLeft=0; e=e.parentElement; }""")
        r.pad_to_voice()
        self.say("In <b>Pins</b>, for example, the firmware project setup asks for a folder. Browse.")
        self.browse("#emu-project")
        self.say("The arrow goes up, the house goes home, and the path box takes a folder you type. Here: the dev-board "
                 "demos that come with embeddyn. In a folder field, <b>Choose this folder</b> takes the folder you are in.")
        self.pick_path("/home/demo/embeddyn/examples/mechatronics/firmware/devboards")
        r.pad_to_voice()
        self.pick_ok()
        r.highlight(r.rect("#emu-project"))
        r.hold(1.0)
        r.highlight(None)
        self.say("A file field lists only the files it expects: ELF files here, starting in the project folder.")
        self.browse("#emu-elf")
        self.pick("bin")
        r.pad_to_voice()
        self.pick("nucleo_l476rg.elf")
        r.hold(0.8)
        self.pick_ok()
        r.highlight(r.rect("#emu-elf"))
        self.say("Paths in a project come back relative to it. The same picker is behind Open, Save as, the scan and the "
                 "board editor.", wait=True)
        r.highlight(None)
        r.js("for (const id of ['emu-project','emu-elf']) { const f=document.getElementById(id); f.value=''; f.dispatchEvent(new Event('change',{bubbles:true})); }")

    def v1_ch4(self):
        r = self.r
        r.chapter("4 · Open a demo project and run it")
        self.ws("design")
        self.say("<b>Open</b> lists the example projects. <b>motion-panel</b> is an own board, made in the board editor: "
                 "an STM32F411 with LEDs, a start button, a knob, an OLED, a servo, a motor and a thermometer.")
        r.click_el("#btn-open", settle=0.8)
        r.pad_to_voice()
        r.click_text("#example-list .menu-item b", "motion-panel.yaml", settle=2.5)
        r.wait_for("return document.querySelector('#schematic .sch-node') !== null", 30)
        self.fit()
        r.pad_to_voice()
        self.say("Its firmware is a real ELF that runs in Renode. Below, the board card: the board drawn to scale, with "
                 "its parts live. Press <b>Run</b>.")
        self.dock_height(470)
        self.run_lab(3.0)
        r.pad_to_voice()
        self.say("<b>Large</b> fills the window with the card. Press the start button on the board with the mouse.")
        if self.board_card():
            self.card_button("Large")
            r.live(2.0, every=0.15)
            btn = r.js("""const s=[...document.querySelectorAll('.board-large svg [data-part], .board-card svg [data-part]')]
                 .find(e=>/start/i.test(e.dataset.part)); if(!s) return null; const b=s.getBoundingClientRect(); return [b.x+b.width/2,b.y+b.height/2]""")
            if btn:
                r.click(*btn, settle=0.4)
            r.live(4.0, every=0.15)
            self.say("Drag the knob and warm the thermometer: the firmware reads them through the ADC and the sensor, "
                     "and the display, the servo and the motor follow.")
            knob = r.js("""const s=[...document.querySelectorAll('svg [data-part]')].find(e=>/angle|knob|pot/i.test(e.dataset.part));
                 if(!s) return null; const b=s.getBoundingClientRect(); return [b.x+b.width/2,b.y+b.height/2]""")
            if knob:
                r.move(*knob)
                r.drag(knob[0] + 60, knob[1] - 80, seconds=1.2)
            r.live(5.0, every=0.15)
            r.key("")
            r.hold_live(0.5)
        r.pad_to_voice()
        self.say("The <b>Serial monitor</b> card shows what the board prints on its serial port; the box below it sends text back.")
        self.show_serial()
        r.live(3.0, every=0.2)
        r.pad_to_voice()
        self.stop_run()

    def v1_end(self):
        self.end_card("You have the Lab running", [
            "<span class=k>./run.sh</span> sets up and starts it; <span class=k>user-env</span> records your tools",
            "Workspaces: Design, Monitor, RF, Firmware, Emulation, Catalog, Builder, Pins, HDL and more",
            "<span class=k>Browse…</span> next to every path field", "Examples under <span class=k>Open ▾</span>"],
            "Next: an Arduino Uno with sensors, a display, an LED matrix and a motor",
            "That is the Lab. In part two we build an Arduino Uno bench with parts from the catalog and run a sketch on it.")

    # =========================================================================================================
    # 2  an Arduino Uno with catalog parts
    # =========================================================================================================
    def v2_ch0(self):
        self.fresh("uno-bench", "data/boards/uno_bench", "data/boards/Uno_bench")
        self.reload()
        self.title_card("embeddyn from zero to hero · 2", "An Arduino Uno with popular parts, a sketch and instruments",
                        ["The parts in the <span class=k>catalog</span>",
                         "An <span class=k>Uno</span> in the board editor: BME280, SSD1306 OLED, MAX7219 matrix, a fan on an L298N",
                         "A <span class=k>sketch</span> built with arduino-cli, tried in Renode",
                         "<span class=k>Run</span> it: the display, the matrix, the fan, the serial port",
                         "<span class=k>Instruments</span>: oscilloscope and multimeter"],
                        ["Part two: an Arduino Uno with popular parts from the catalog: a weather sensor, an OLED display, "
                         "an LED matrix and a fan on a motor driver. Then a real sketch on it, in Renode."])

    def v2_ch1(self):
        r = self.r
        r.chapter("1 · The parts in the catalog")
        self.ws("catalog")
        self.say("The catalog knows about two thousand parts, and says what emulates each one: a Renode model, a "
                 "dev board, or only its shape.")
        r.pad_to_voice()
        for search, line in (("bme280", "The BME280 sensor: temperature, humidity and pressure on I2C. Its Renode model "
                                        "answers like the chip, so the Adafruit library works unchanged."),
                             ("ssd1306", "The SSD1306 OLED, 128 by 64 dots. The model keeps the display RAM and the Lab "
                                         "shows the glass."),
                             ("max7219", "A MAX7219 LED matrix, and"),
                             ("l298n", "the L298N, a dual H-bridge for a DC motor.")):
            self.say(line)
            self.field("#componentSearch", search)
            r.hold_live(0.8)
            try:
                r.click_el("#componentRows tr[data-index]", settle=1.2)
            except LookupError:
                pass
            r.pad_to_voice()

    def v2_ch2(self):
        r = self.r
        r.chapter("2 · An Uno in the board editor")
        self.ws("design")
        r.click_el("#btn-new", settle=1.0)
        self.say("In Design, <b>＋ Add component…</b>, <b>Board</b> brings a board into the Lab. Start from a board Renode knows: the Arduino Uno.")
        r.click_el("#btn-add", settle=1.0)
        r.click_el("#btn-board", settle=1.0)
        r.wait_for("return !!document.getElementById('be-known')", 60)
        r.hold_live(0.5)
        r.pad_to_voice()
        r.click_el("#be-known", settle=0.2)
        r.type("arduino_uno (arduino)")
        r.key("")
        r.wait_for("return !!document.getElementById('be-add')", 60)
        r.hold_live(1.0)
        self.say("Its LED on D13 comes with it. Give the board a name and the Uno's real size, 68.6 by 53.3 millimetres.")
        self.be_board_field("Name", "Uno bench")
        self.be_board_field("Size", "68.6", 0)
        self.be_board_field("Size", "53.3", 1)
        r.pad_to_voice()
        self.say("Now the parts. <b>Add a part</b>: the OLED, on the Uno's I2C bus, called twi on this chip; address 0x3C.")
        self.be_add("oled")
        self.be_option("Label", "OLED")
        self.be_option("Id", "screen")
        self.be_part_field("bus", "twi", select=True)
        self.be_option("Place", "50")
        self.be_option("Place", "36", index=1)
        r.pad_to_voice()
        self.say("The BME280: a sensor part with the chip chosen from the list, on the same bus at 0x76.")
        self.be_add("sensor")
        self.be_option("Label", "BME280")
        self.be_option("Id", "weather")
        self.be_option("chip", "BME280", select=True)
        self.be_part_field("bus", "twi", select=True)
        self.be_option("I2C address", "0x76")
        self.be_option("Place", "14")
        self.be_option("Place", "36", index=1)
        r.pad_to_voice()
        self.say("The LED matrix: data, clock and load on D12, D11 and D10, which are PB4, PB3 and PB2.")
        self.be_add("led_matrix")
        self.be_option("Label", "LED matrix")
        self.be_option("Id", "matrix")
        for role, pin in (("din", "PB4"), ("clk", "PB3"), ("cs", "PB2")):
            self.be_part_field(role, pin)
        self.be_option("Place", "100")
        self.be_option("Place", "27", index=1)
        r.pad_to_voice()
        self.say("And a DC motor on an H-bridge, the fan: inputs on D7 and D8, the PWM enable on D5; 3000 rpm at 9 volts.")
        self.be_add("dc_motor")
        self.be_option("Label", "Fan")
        self.be_option("Id", "fan")
        for role, pin in (("in1", "PD7"), ("in2", "PB0"), ("enable", "PD5")):
            self.be_part_field(role, pin)
        self.be_option("speed without load", "3000")
        self.be_option("Place", "140")
        self.be_option("Place", "27", index=1)
        r.pad_to_voice()
        self.say("No part is crossed out any more: every one is wired. Tick <b>3-D</b> to see the bench in three dimensions.")
        try:
            r.click_el("#be-space", settle=2.0)
            r.hold_live(1.5)
            r.click_el("#be-space", settle=1.0)
        except LookupError:
            pass
        r.pad_to_voice()

    def v2_ch3(self):
        r = self.r
        r.chapter("3 · The sketch: arduino-cli, then Try in Renode")
        (WS / "uno-bench" / "uno_bench").mkdir(parents=True, exist_ok=True)
        shutil.copy(ASSETS / "uno_bench.ino", WS / "uno-bench" / "uno_bench" / "uno_bench.ino")
        src = (ASSETS / "uno_bench.ino").read_text()
        self.code_card("uno_bench/uno_bench.ino: the sketch, with the usual Adafruit and LedControl libraries",
                       src[src.index("void loop()"):].strip())
        self.say("The sketch reads the BME280, runs the fan faster as it gets warmer, draws a bar on the matrix, and "
                 "writes the values to the OLED and the serial port. Plain Arduino code.", wait=True)
        self.term("bash: ~/embeddyn-tutorial/uno-bench")
        self.say("Build it with <b>arduino-cli</b> for the Uno.")
        out = self.sh("arduino-cli compile --fqbn arduino:avr:uno --output-dir build uno_bench", cwd=f"{SWS}/uno-bench")
        self.cmd("arduino-cli compile --fqbn arduino:avr:uno --output-dir build uno_bench", out, where="~/embeddyn-tutorial/uno-bench", tail=4)
        r.pad_to_voice()
        r.terminal(False)
        self.say("Back in the board editor, <b>Browse</b> for the firmware: the ELF that arduino-cli wrote.")
        self.browse("#be-firmware")
        self.pick_path(f"{SWS}/uno-bench/build")
        self.pick("uno_bench.ino.elf")
        self.pick_ok()
        r.pad_to_voice()
        self.say("<b>Try in Renode</b> loads the board, asks every part for an answer and starts the firmware.")
        self.be_try()
        r.pad_to_voice()
        r.highlight(r.rect("#be-findings"))
        self.say("Renode runs it: the sketch found the sensor and the display, and prints its readings.", wait=True)
        r.highlight(None)
        self.say("<b>Save and add to the schematic</b>: the board goes into your boards folder, and into the project, "
                 "with its card, controls and serial monitor wired.")
        r.click_el("#be-insert", settle=2.5)
        r.wait_for("return document.querySelector('#schematic .sch-node') !== null", 30)
        self.fit()
        r.pad_to_voice()

    def v2_ch4(self):
        r = self.r
        r.chapter("4 · Run it")
        self.say("Run it for a minute, in real time.")
        self.set_inspector_project_duration("60")
        if not r.js("return document.getElementById('opt-realtime').checked"):
            r.click_el("#opt-realtime", settle=0.3)
        self.dock_height(520)
        self.run_lab(3.0)
        r.pad_to_voice()
        self.say("The card shows the bench: the OLED with the sketch's text, the matrix, the fan, the LED blinking.")
        if self.board_card():
            self.card_button("Large")
            r.live(5.0, every=0.15)
            r.key("")
            r.hold_live(0.5)
        r.pad_to_voice()
        self.say("The slider is the temperature the BME280 measures. Make it warmer: the fan speeds up, the bar grows, "
                 "and the OLED shows the new reading.")
        self.drag_slider(0, 0.5, 0.7, seconds=2.0, card_text="temperature")
        r.live(5.0, every=0.15)
        if self.board_card():
            self.card_button("Large")
            r.live(4.0, every=0.15)
            r.key("")
            r.hold_live(0.5)
        r.pad_to_voice()
        self.say("The <b>Serial monitor</b> card is the Uno's serial port: the sketch's readings, line by line.")
        self.show_serial()
        r.live(3.0, every=0.2)
        r.pad_to_voice()
        self.stop_run()

    def v2_ch5(self):
        r = self.r
        r.chapter("5 · Instruments")
        self.dock_height(260)
        self.say("To look closer, add instruments from the library: an oscilloscope and a multimeter.")
        n = {}
        n["scope"] = self.add_part("oscilloscope", "Oscilloscope")
        n["dmm"] = self.add_part("multimeter", "Multimeter")
        self.fit()
        r.pad_to_voice()
        board = self.aj("return st.graph.nodes.find(n => (n.part || '').includes('uno_bench') || n.id.includes('uno_bench')).id")
        ports = self.aj("return st.graph.nodes.find(n => n.id === A[0]).ports.filter(p => p.direction !== 'in').map(p => p.name)", board)
        temp = next((p for p in ports if "temperature" in p), None)
        fan = next((p for p in ports if p.endswith("fan") or "fan" in p), None)
        self.say("Wire the fan speed and the temperature to the scope, and the fan speed to the multimeter too.")
        if fan:
            self.wire((board, fan), (n["scope"], "A"))
            self.wire((board, fan), (n["dmm"], "A"))
        src = self.aj("return (st.graph.nodes.find(n => n.id.endsWith('weather_temperature') && n.id !== A[0]) || {}).id || null", board)
        if src:
            self.wire((src, "value"), (n["scope"], "B"))
        elif temp:
            self.wire((board, temp), (n["scope"], "B"))
        r.pad_to_voice()
        self.set_inspector_project_duration("20")
        self.dock_height(470)
        self.say("Run again and warm the sensor in steps.")
        self.run_lab(3.0)
        self.drag_slider(0, 0.5, 0.6, seconds=1.0, card_text="temperature")
        r.live(4.0, every=0.15)
        self.drag_slider(0, 0.6, 0.72, seconds=1.0, card_text="temperature")
        r.live(3.0, every=0.15)
        r.pad_to_voice()
        self.say("Further down the dock: the scope draws the temperature and the fan speed live, and the multimeter "
                 "shows the speed now.")
        self.show_card("scope")
        r.live(6.0, every=0.15)
        r.pad_to_voice()
        self.stop_run()
        self.show_card("scope")
        self.say("After the run, the <b>replay</b> slider scrubs through the recording; <b>CSV</b> exports every signal.")
        x, y, w, h = r.rect("#time-cursor")
        r.move(x + w * 0.95, y + h / 2)
        r.drag(x + w * 0.3, y + h / 2, seconds=2.0)
        r.hold_live(0.6)
        r.pad_to_voice()

    def set_inspector_project_duration(self, value):
        """The project's own duration: click the empty schematic (the inspector shows the project), then set it."""
        x, y, w, h = self.r.rect("#schematic")
        self.r.click(x + w - 40, y + 60, settle=0.5)
        head = self.r.js("return document.getElementById('inspector').innerText.split('\\n')[0]")
        try:
            self.set_inspector("duration", value)
        except LookupError:
            print("   no project duration field; the inspector shows", head, flush=True)

    def v2_end(self):
        self.end_card("Your Uno bench", [
            "<span class=k>＋ Board…</span> ▸ a board Renode knows ▸ parts with their pins and buses",
            "A real sketch: <span class=k>arduino-cli compile</span>, the ELF in Renode",
            "BME280, SSD1306, MAX7219 and an L298N fan, live on the board card",
            "Oscilloscope, multimeter, replay and CSV"],
            "Next: an STM32 Nucleo, built and debugged with breakpoints",
            "Your own Arduino bench, with a real sketch on emulated parts. Part three debugs an STM32 program with "
            "breakpoints.")

    # =========================================================================================================
    # 3  STM32: build, run, debug
    # =========================================================================================================
    def v3_ch0(self):
        self.fresh("nucleo-chaser")
        self.reload()
        self.title_card("embeddyn from zero to hero · 3", "An STM32 Nucleo: build, run and debug, all emulated",
                        ["A bare-metal <span class=k>STM32L476</span> project, built with make",
                         "<span class=k>Emulation setup</span>: debug.sh, gdb.sh, VS Code launch, lab.yaml",
                         "<span class=k>Run</span> it on an emulated NUCLEO-L476RG in the Lab",
                         "<span class=k>Breakpoints</span> and watchpoints with GDB on Renode",
                         "The same in <span class=k>VS Code</span>"],
                        ["Part three: an STM32 program on an emulated Nucleo board. We build it, run it in the Lab, and "
                         "debug it with breakpoints, without any hardware."])

    def v3_ch1(self):
        r = self.r
        r.chapter("1 · The firmware project")
        shutil.copytree(ASSETS / "l476-chaser", WS / "nucleo-chaser", dirs_exist_ok=True)
        src = (ASSETS / "l476-chaser" / "main.c").read_text()
        self.code_card("nucleo-chaser/main.c: four LEDs in turn, the button reverses, USART2 reports the laps",
                       src[src.index("static void wait_ms"):src.index("static void init")].strip() + "\n\n" +
                       src[src.index("int main(void)"):].strip())
        self.say("The program: a SysTick millisecond counter, LEDs on PA5, PA6, PA7 and PB0 lit in turn, the user "
                 "button on PC13 turns the direction round, and USART2 counts the laps. On the Nucleo, PA5 is the "
                 "green LED.", wait=True)
        mk = (ASSETS / "l476-chaser" / "Makefile").read_text()
        self.code_card("nucleo-chaser/Makefile: arm-none-eabi-gcc, no vendor library", mk.strip())
        self.say("No vendor library: a startup file, a linker script for the 1 megabyte of flash and the first 96 kilobytes of "
                 "RAM, and a Makefile that calls the Arm GCC with debug information.", wait=True)
        self.term("bash: ~/embeddyn-tutorial/nucleo-chaser")
        self.say("Build it with <b>make</b> and the Arm GCC.")
        out = self.sh("make", cwd=f"{SWS}/nucleo-chaser")
        self.cmd("make", out, where="~/embeddyn-tutorial/nucleo-chaser", lines=1)
        r.pad_to_voice()
        r.terminal(False)

    def v3_ch2(self):
        r = self.r
        r.chapter("2 · Emulation setup for the project")
        self.say("In <b>Pins</b>, <b>Firmware project: emulation setup</b> prepares a project for Renode and the Lab. "
                 "Choose the board, the NUCLEO-L476RG.")
        self.ws("pins")
        r.pad_to_voice()
        self.select("#emu-board", "nucleo_l476rg")
        self.say("The project folder, with Browse.")
        self.browse("#emu-project")
        self.pick_path(SWS)
        self.pick("nucleo-chaser")
        self.pick_ok()
        r.pad_to_voice()
        self.say("The ELF, relative to the project.")
        self.field("#emu-elf", "build/chaser.elf")
        r.pad_to_voice()
        self.say("<b>Set up</b>.")
        r.click_el("#emu-run", settle=2.0)
        r.highlight(r.rect("#emu-report"))
        self.say("It wrote env.sh with this computer's tool paths, debug.sh, which starts the board in Renode with a "
                 "GDB server, gdb.sh, the VS Code tasks and launch configuration, and lab.yaml, a Lab project for it.",
                 wait=True)
        r.highlight(None)

    def v3_ch3(self):
        r = self.r
        r.chapter("3 · Run it in the Lab")
        self.say("<b>Open lab.yaml</b>: the Nucleo with our ELF, its LED, the user button and the serial monitor, "
                 "already wired.")
        r.click_el("#emu-open", settle=2.5)
        r.wait_for("return document.querySelector('#schematic .sch-node') !== null", 30)
        self.fit()
        r.pad_to_voice()
        self.set_inspector_project_duration("30")
        if not r.js("return document.getElementById('opt-realtime').checked"):
            r.click_el("#opt-realtime", settle=0.3)
        self.dock_height(430)
        self.say("Run. The green LED flashes once per lap, and the serial monitor counts the laps.")
        self.run_lab(4.0)
        r.pad_to_voice()
        self.say("Hold the user button, B1: the firmware turns the chaser round and says so.")
        self.hold_switch("B1", 1.5)
        r.live(3.0, every=0.15)
        r.pad_to_voice()
        self.say("The serial monitor shows what the firmware printed: the laps, and the button.")
        self.show_serial()
        r.live(3.0, every=0.2)
        r.pad_to_voice()
        self.stop_run()

    def gdb_session(self, commands):
        """Run GDB against debug.sh's Renode and return [(command, output)]."""
        mark = "@@tv@@"
        args = " ".join(f"-ex {shlex.quote(c)} -ex 'echo {mark}\\n'" for c in commands)
        script = (f"( sleep 300 </dev/null 2>/dev/null | ./debug.sh > /dev/shm/tutvid/debug.log 2>&1 & ) >/dev/null 2>&1; "
                  f"for i in $(seq 120); do grep -q 'GDB server with all CPUs started' /dev/shm/tutvid/debug.log 2>/dev/null && break; sleep 0.5; done; "
                  f"timeout 90 ./gdb.sh -q -batch build/chaser.elf -ex 'echo {mark}\\n' {args}; "
                  f"pkill -f 'StartGdbServe[r] 3333' ; pkill -f '^sleep 30[0]$'; sleep 1; cat /dev/shm/tutvid/debug.log | head -12")
        out = self.sh(script, cwd=f"{SWS}/nucleo-chaser", timeout=200)
        log = out.split(mark)
        server = log[-1]
        chunks = [c.strip("\n") for c in log[1:-1]]
        return list(zip(commands, chunks)), server

    def v3_ch4(self):
        r = self.r
        r.chapter("4 · Breakpoints with GDB on Renode")
        commands = ["target remote :3333", "monitor reset init", "break main", "continue", "break led_set",
                    "continue", "backtrace", "info args", "print leds[index]", "info registers pc sp lr", "x/4i $pc", "finish",
                    "print/x *(unsigned *)0x48000014", "print ticks",
                    "delete 2", "watch laps", "continue", "continue", "set var direction = -1", "delete", "detach"]
        session, server = self.gdb_session(commands)
        self.term("bash: ~/embeddyn-tutorial/nucleo-chaser")
        self.say("<b>debug.sh</b> starts the board in Renode with a GDB server on port 3333; the program waits for the "
                 "debugger.")
        lines = [l for l in server.splitlines() if "GDB server" in l or "Loading block" in l or "Renode, version" in l]
        self.cmd("./debug.sh &", "\n".join(lines[:4]), where="~/embeddyn-tutorial/nucleo-chaser", lines=1)
        r.pad_to_voice()
        self.say("<b>gdb.sh</b> is the Arm GDB from env.sh. Connect, and reset the board to the start.")
        self.cmd("./gdb.sh -q build/chaser.elf", where="~/embeddyn-tutorial/nucleo-chaser")
        notes = {"break main": "A breakpoint on main, and continue: it stops there.",
                 "break led_set": "A breakpoint in led_set. Continue: the first LED is about to switch on.",
                 "backtrace": "The call stack, the arguments, and the LED it is about to switch: port A, pin 5.",
                 "info registers pc sp lr": "The core's registers, and the next instructions, disassembled.",
                 "finish": "Finish the function, and read GPIOA's output register: bit 5 is set, the LED is on. "
                           "The SysTick counter says how many milliseconds have passed.",
                 "delete 2": "Now a watchpoint on the lap counter: continue, and GDB stops when a lap is done, with "
                             "the old and the new value.",
                 "set var direction = -1": "Change a variable: the chaser now runs backwards. Delete the "
                                           "breakpoints and let it go."}
        for command, output in session:
            if command in notes:
                r.pad_to_voice()
                self.say(notes[command])
            r.term_type(command, prompt="(gdb) ", cps=26)
            if output:
                r.term_out(output, lines_per_frame=2)
            r.hold(0.3)
        r.pad_to_voice()
        r.hold(1.0)

    def v3_ch5(self):
        r = self.r
        r.chapter("5 · The same in VS Code")
        launch = json.loads((WS / "nucleo-chaser" / ".vscode" / "launch.json").read_text())
        renode = [c for c in launch.get("configurations", []) if "Renode" in c.get("name", "")]
        text = json.dumps({"configurations": renode[:1]}, indent=2)
        self.code_card(".vscode/launch.json: cortex-debug on Renode's GDB server", text)
        self.say("For VS Code, the setup wrote this launch configuration for the cortex-debug extension. Open the "
                 "folder and press F5.", wait=True)
        self.say("The build task runs make, the server task starts debug.sh, and cortex-debug connects to port 3333 "
                 "and stops at main. Breakpoints in the margin, variables, the call stack and the registers work as "
                 "on a real board.", wait=True)
        dbg = (WS / "nucleo-chaser" / "debug.sh").read_text()
        self.code_card("debug.sh: the board in Renode, a GDB server on port 3333", dbg.strip())
        self.say("debug.sh is a short script: it reads env.sh and starts the board's Renode script with the ELF. "
                 "It never touches a probe; the board is emulated.", wait=True)
        tasks = (WS / "nucleo-chaser" / ".vscode" / "tasks.json").read_text()
        self.code_card(".vscode/tasks.json: build, Renode GDB server, stop", tasks)
        r.hold(2.5)
        r.terminal(False)

    def v3_end(self):
        self.end_card("Built, run and debugged, without a board", [
            "A bare-metal STM32L476 project, built with <span class=k>make</span>",
            "<span class=k>Emulation setup</span>: debug.sh, gdb.sh, VS Code tasks and launch, lab.yaml",
            "The NUCLEO-L476RG in the Lab: LED, button, console",
            "GDB: breakpoints, backtrace, registers, watchpoints, changing variables"],
            "Next: a board from its Gerber files to an exact 3-D model",
            "The whole loop of build, run and debug, emulated. Part four reads a board from its manufacturing files.")

    # =========================================================================================================
    # 4  board files to netlist to the exact 3-D board
    # =========================================================================================================
    def v4_ch0(self):
        self.fresh("demo-board")
        self.reload()
        self.title_card("embeddyn from zero to hero · 4", "From a board's Gerber files to an emulated, exact 3-D board",
                        ["The <span class=k>fabrication files</span>: Gerbers, drill, placement, assembly PDF",
                         "<span class=k>Scan</span> them in the Lab: parts, pins and nets",
                         "<span class=k>Import & open</span>: an emulated board running its firmware",
                         "The <span class=k>exact 3-D board</span>, its LEDs lit by the firmware",
                         "The same from the command line, and a .glb to take away"],
                        ["Part four: a board where only the manufacturing files are left. We read the netlist from the "
                         "Gerbers, emulate the board, and see it in 3-D, exactly as it was made."])

    def v4_ch1(self):
        r = self.r
        r.chapter("1 · The board's fabrication files")
        subprocess.run([sys.executable, str(HERE / "demo_board.py"), str(WS / "demo-board")], check=True,
                       capture_output=True)
        (WS / "demo-board" / "firmware").mkdir(exist_ok=True)
        self.term("bash: ~/embeddyn-tutorial/demo-board")
        self.say("A small board: what was sent to the board house and the assembler. Gerbers with drill files and a job "
                 "file, a placement file, and the assembly drawing with its parts list.")
        out = self.sh("find . -type f | sort", cwd=f"{SWS}/demo-board")
        self.cmd("find . -type f | sort", out, where="~/embeddyn-tutorial/demo-board", lines=3)
        r.pad_to_voice()
        pos = (WS / "demo-board" / "demo-top.pos").read_text().splitlines()
        self.code_card("demo-top.pos: the placement file", "\n".join(pos[:22]))
        self.say("The placement file names every part: reference, value, footprint, position and rotation. The Gerbers "
                 "know where the copper is, this file knows what sits on it.", wait=True)
        self.term("bash: ~/embeddyn-tutorial/demo-board")
        self.say("Its firmware is the LED chaser from part three, built for this board's microcontroller.")
        out = self.sh(f"cp -r {SWS}/../embeddyn/tools/tutorial_video/assets/l476-chaser/* firmware/ && make -C firmware -s", cwd=f"{SWS}/demo-board")
        self.cmd("make -C firmware -s", out, where="~/embeddyn-tutorial/demo-board", lines=2)
        r.pad_to_voice()
        r.terminal(False)

    def v4_ch2(self):
        r = self.r
        r.chapter("2 · Scan the board files in the Lab")
        self.ws("design")
        self.dock_height(60)
        r.click_el('#view-tabs [data-view="scan"]', settle=0.8)
        self.say("In Design, the <b>Scan</b> tab reads boards. Choose <b>Board files</b>.")
        self.select("#sc-mode", "files")
        r.pad_to_voice()
        self.say("The Gerbers: the folder, a zip or the files. Browse to the fab folder.")
        self.browse("#sc-gerbers")
        self.pick_path(f"{SWS}/demo-board")
        self.pick("fab")
        self.pick_ok()
        r.pad_to_voice()
        self.say("The drill files are found in the folder. Add the placement file and the assembly PDF.")
        self.browse("#sc-pos")
        self.pick_path(f"{SWS}/demo-board")
        self.pick("demo-top.pos")
        self.pick_ok()
        self.browse("#sc-pdf")
        self.pick_path(f"{SWS}/demo-board")
        self.pick("demo-assembly.pdf")
        self.pick_ok()
        r.pad_to_voice()
        self.say("The results go to a scan folder next to the files.")
        self.field("#sc-out", f"{SWS}/demo-board/scan")
        r.pad_to_voice()
        self.say("<b>Scan</b>.")
        r.click_el("#sc-run", settle=1.0)
        r.wait_for("return /parts|nets/i.test(document.getElementById('sc-summary').textContent) && !/scanning|reading/i.test(document.getElementById('sc-status').textContent)", 180)
        r.hold_live(1.5)
        self.say("The Gerbers carry X2 attributes, so every pad has its part, pin number, pin name and net: the netlist "
                 "is exact. The top copper is coloured by net.", wait=True)
        self.say("Click a part: the microcontroller, an STM32L476 in an LQFP-64, with its pins and where its data came "
                 "from.")
        try:
            r.click_text("#sc-list *", "U1", settle=1.5)
        except LookupError:
            pass
        r.pad_to_voice()
        self.say("The <b>Nets</b> list; click one and its pins light up: PA5 runs from the microcontroller to R1.")
        try:
            r.click_text("#sc-listtabs *", "Nets", settle=0.6)
            r.click_text("#sc-list *", "PA5", settle=1.5)
        except LookupError:
            pass
        r.pad_to_voice()
        self.say("The pages: the bottom layer, a draft schematic with net labels, and the assembly drawing.")
        tabs = r.js("return [...document.querySelectorAll('#sc-pagetabs button')].map(b=>b.textContent.trim())") or []
        for t in tabs[1:4]:
            r.click_text("#sc-pagetabs button", t, settle=1.4)
            r.hold(1.2)
        r.pad_to_voice()
        self.say("The assembly drawing adds what the Gerbers lack: values and part numbers from its parts list, so the "
                 "microcontroller is known by name and gets its Renode model.", wait=True)
        if tabs:
            r.click_text("#sc-pagetabs button", tabs[0], settle=0.8)
        r.pad_to_voice()

    def v4_ch3(self):
        r = self.r
        r.chapter("3 · Import & open: an emulated board")
        self.say("<b>Import as an emulated board</b> turns the netlist into a Renode board and a project.")
        r.js("document.getElementById('sc-importbox').open = true")
        r.hold_live(0.6)
        self.field("#sc-title", "demo board")
        r.pad_to_voice()
        self.say("The files name D1 to D4 green, yellow, red and blue, 0603 parts; tell the importer to emulate them as "
                 "LEDs: D1 equals led, and so on.")
        self.field("#sc-subst", "D1=led, D2=led, D3=led, D4=led")
        r.pad_to_voice()
        self.say("The firmware: the chaser we just built.")
        self.browse("#sc-fw")
        self.pick_path(f"{SWS}/demo-board/firmware/build")
        self.pick("chaser.elf")
        self.pick_ok()
        r.pad_to_voice()
        self.say("<b>Import & open</b>.")
        r.click_el("#sc-import", settle=2.0)
        r.wait_for("return document.querySelector('#schematic .sch-node') !== null || /error/i.test(document.getElementById('sc-import-result').textContent)", 120)
        r.hold_live(1.5)
        if r.js("return document.querySelector('#view-tabs .active').dataset.view") != "schematic":
            r.click_el('#view-tabs [data-view="schematic"]', settle=0.8)
        self.fit()
        self.say("The project: the STM32L476 in Renode with the board's firmware, an LED for each of D1 to D4 on its "
                 "pin, and a card with the board in 3-D.", wait=True)

    def v4_ch4(self):
        r = self.r
        r.chapter("4 · The exact 3-D board, lit by the firmware")
        self.set_inspector_project_duration("30")
        if not r.js("return document.getElementById('opt-realtime').checked"):
            r.click_el("#opt-realtime", settle=0.3)
        self.dock_height(560)
        self.say("The 3-D card is the board as it was made: the outline, every hole, the copper, mask and silk from the "
                 "Gerbers, and each part from the placement file, here with KiCad's own 3-D models.")
        r.hold_live(2.0)
        canvas = r.js("""const c=[...document.querySelectorAll('#instrument-grid canvas')].sort((a,b)=>b.width*b.height-a.width*a.height)[0];
            if(!c) return null; c.scrollIntoView({block:'nearest'}); const b=c.getBoundingClientRect(); return [b.x,b.y,b.width,b.height]""")
        if canvas:
            x, y, w, h = canvas
            r.move(x + w * 0.5, y + h * 0.5)
            r.drag(x + w * 0.62, y + h * 0.42, seconds=1.5)
        r.pad_to_voice()
        self.say("Run. The firmware drives PA5, PA6, PA7 and PB0, and the LEDs on the 3-D board light in turn.")
        self.run_lab(6.0)
        r.pad_to_voice()
        large = r.js("return [...document.querySelectorAll('#instrument-grid .card button')].some(b=>b.textContent.trim()==='Large')")
        if large:
            r.click_text("#instrument-grid .card button", "Large", settle=1.0)
            r.live(5.0, every=0.12)
            if canvas:
                cx, cy = r.js("return [innerWidth/2, innerHeight/2]")
                r.move(cx, cy)
                r.drag(cx - 140, cy + 40, seconds=1.8)
            r.live(4.0, every=0.12)
            r.key("")
            r.hold_live(0.5)
        self.say("Each LED card shows its brightness as the firmware switches the pins: the same values that light the "
                 "3-D board.")
        r.live(4.0, every=0.15)
        r.pad_to_voice()
        self.stop_run()

    def v4_ch5(self):
        r = self.r
        r.chapter("5 · From the command line, and a .glb")
        self.term("bash: ~/embeddyn-tutorial/demo-board")
        self.say("The same reader on the command line writes the netlist, a report and the overlays.")
        out = self.sh(f"{self.py()}.mechatronics.importer.pcb_files fab --pos demo-top.pos --pdf demo-assembly.pdf --out cli",
                      cwd=f"{SWS}/demo-board", timeout=300)
        self.cmd("python -m embeddyn.mechatronics.importer.pcb_files fab --pos demo-top.pos --pdf demo-assembly.pdf --out cli",
                 out, where="~/embeddyn-tutorial/demo-board", lines=3, tail=14)
        r.pad_to_voice()
        self.say("<b>board exact</b> exports the 3-D board as a glTF file for Blender, CAD or a simulator, and a picture.")
        out = self.sh(f"{self.py()} mechatronics board exact fab --pos demo-top.pos -o demo-board.glb --png demo-board.png",
                      cwd=f"{SWS}/demo-board", timeout=300)
        self.cmd("embeddyn mechatronics board exact fab --pos demo-top.pos -o demo-board.glb --png demo-board.png", out,
                 where="~/embeddyn-tutorial/demo-board", lines=2)
        r.pad_to_voice()
        png = WS / "demo-board" / "demo-board.png"
        if png.is_file():
            import base64
            data = base64.b64encode(png.read_bytes()).decode()
            r.terminal(False)
            r.card(f"<h2>demo-board.png, written by <span class=k>board exact</span></h2>"
                   f"<img src='data:image/png;base64,{data}' style='max-width:1200px;max-height:640px;border-radius:8px'>")
            self.say("KiCad's 3-D library is read where you keep it, through EMBEDDYN_KICAD_3D; without it, every part "
                     "gets a body from its package size.", wait=True)
            r.card("")
        r.terminal(False)

    def v4_end(self):
        self.end_card("From fabrication files to a running board", [
            "Gerbers (X2), drill, placement and assembly PDF: an exact netlist",
            "<span class=k>Import & open</span>: Renode board, firmware, LEDs on their pins",
            "The exact 3-D board, lit by the emulated firmware",
            "<span class=k>pcb_files</span> and <span class=k>board exact</span> on the command line"],
            "Next: your own board, a new sensor and another microcontroller",
            "A board read back from its files, emulated and shown as it was made. The last part makes a board of your "
            "own and adds a sensor and a chip.")

    # =========================================================================================================
    # 5  an own board, a new sensor, another MCU
    # =========================================================================================================
    def v5_ch0(self):
        self.fresh("my-board", "sensors", "data/boards/my_board", "data/boards/My_board")
        self.reload()
        self.title_card("embeddyn from zero to hero · 5", "Your own board, a sensor embeddyn lacks, and another MCU",
                        ["Is my microcontroller there? <span class=k>target find</span> and <span class=k>target check</span>",
                         "A board <span class=k>from scratch</span> in the board editor",
                         "A new sensor: <span class=k>sensor new</span> and <span class=k>sensor try</span>",
                         "Run your board"],
                        ["The last part: your own hardware. We check that the microcontroller is there, draw a board from "
                         "scratch, start a model for a sensor embeddyn does not have yet, and run the board."])

    def v5_ch1(self):
        r = self.r
        r.chapter("1 · Is the microcontroller there?")
        self.term("bash: ~/embeddyn-tutorial")
        self.say("<b>target find</b> tells what embeddyn has for a part number: a Renode chip file, a relative, an "
                 "agent profile.")
        for part in ("STM32L476RG", "STM32G431CB"):
            out = self.sh(f"{self.py()} mechatronics target find {part}")
            self.cmd(f"embeddyn mechatronics target find {part}", out, lines=2)
            r.hold(0.6)
        r.pad_to_voice()
        self.say("<b>target check</b> loads the chip file in Renode and runs a small program that writes OK through a "
                 "UART: proof that the core, the memory map and the serial port work.")
        out = self.sh(f"{self.py()} mechatronics target check cpus/st/stm32g431", timeout=300)
        self.cmd("embeddyn mechatronics target check cpus/st/stm32g431", out, lines=1)
        r.pad_to_voice()
        self.say("When there is no file yet, <b>target new</b> starts one from the closest relative; the add-target guide "
                 "goes through the rest.", wait=True)
        r.terminal(False)

    def v5_ch2(self):
        r = self.r
        r.chapter("2 · A board from scratch")
        (WS / "my-board").mkdir(parents=True, exist_ok=True)
        out = self.sh(f"cp -r ../embeddyn/tools/tutorial_video/assets/l476-chaser/* my-board/ && make -C my-board -s")
        self.ws("design")
        r.click_el("#btn-new", settle=1.0)
        self.say("Our board has an STM32L476RG, four LEDs and a button. <b>＋ Add component…</b>, <b>Board</b>, <b>From scratch</b>: name the "
                 "microcontroller.")
        r.click_el("#btn-add", settle=1.0)
        r.click_el("#btn-board", settle=1.0)
        r.wait_for("return !!document.getElementById('be-new-chip')", 60)
        r.pad_to_voice()
        self.field("#be-new-chip", "STM32L476RG")
        r.click_text("#board-editor .be-card button", "Start", settle=1.5)
        r.wait_for("return !!document.getElementById('be-add')", 60)
        r.hold_live(1.0)
        self.say("Name it, and give it its size: 60 by 40 millimetres.")
        self.be_board_field("Name", "My board")
        self.be_board_field("Size", "60", 0)
        self.be_board_field("Size", "40", 1)
        r.pad_to_voice()
        self.say("Four LEDs, on PA5, PA6, PA7 and PB0, each with its colour.")
        for n, (pin, colour, x) in enumerate((("PA5", "green", 32), ("PA6", "yellow", 38), ("PA7", "red", 44),
                                              ("PB0", "blue", 50)), 1):
            self.be_add("led")
            self.be_option("Label", f"D{n}")
            self.be_part_field("pin", pin)
            self.be_option("colour", colour)
            self.be_option("Place", str(x))
            self.be_option("Place", "30", index=1)
        r.pad_to_voice()
        self.say("A push button on PC13. It pulls the pin low, so it is active low.")
        self.be_add("button")
        self.be_option("Label", "SW1")
        self.be_part_field("pin", "PC13")
        self.be_option("Place", "16")
        self.be_option("Place", "30", index=1)
        r.pad_to_voice()
        self.say("Tick <b>3-D</b>: the same board with bodies for the parts, to check the layout before it is made.")
        try:
            r.click_el("#be-space", settle=2.0)
            r.hold_live(3.0)
            r.click_el("#be-space", settle=1.0)
        except LookupError:
            pass
        r.pad_to_voice()
        self.say("The console is USART2, and the firmware is the chaser from part three.")
        p = r.js("""const f=[...document.querySelectorAll('#be-board .be-field')].find(f=>f.querySelector('span').textContent.trim()==='Console');
            const s=f.querySelector('select'); const b=s.getBoundingClientRect(); return [b.x+b.width/2,b.y+b.height/2]""")
        r.click(*p, settle=0.2)
        r.js("""const f=[...document.querySelectorAll('#be-board .be-field')].find(f=>f.querySelector('span').textContent.trim()==='Console');
            const s=f.querySelector('select'); s.value='usart2'; s.dispatchEvent(new Event('input',{bubbles:true})); s.dispatchEvent(new Event('change',{bubbles:true}))""")
        r.key("\ue00c")
        r.hold_live(0.6)
        print("   console:", r.js("""return [...document.querySelectorAll('#be-board .be-field')].find(f=>f.querySelector('span').textContent.trim()==='Console').querySelector('select').value"""), flush=True)
        self.browse("#be-firmware")
        self.pick_path(f"{SWS}/my-board/build")
        self.pick("chaser.elf")
        self.pick_ok()
        r.pad_to_voice()
        self.say("<b>Try in Renode</b>.")
        self.be_try()
        r.highlight(r.rect("#be-findings"))
        r.pad_to_voice()
        r.hold(1.5)
        r.highlight(None)
        self.say("<b>Save</b>: the board is a folder with a board.yaml in your boards folder, and appears under Dev "
                 "boards.")
        r.click_el("#be-save", settle=1.5)
        r.pad_to_voice()

    def v5_ch3(self):
        r = self.r
        r.chapter("3 · A sensor embeddyn does not have yet")
        self.say("Say the board gets a MAX31875 temperature sensor, which embeddyn does not have yet. <b>sensor new</b> "
                 "writes three files that already work together: a Renode model, a C driver and the bench cases.")
        r.click_el("#be-insert", settle=2.5) if r.js("return !document.getElementById('board-editor').classList.contains('hidden')") else None
        self.term("bash: ~/embeddyn-tutorial")
        cmd = ('sensor new MAX31875 -c temperature:degC:-50:150 --kind word --address 0x48 '
               '--maker "Analog Devices" -o sensors/max31875')
        out = self.sh(f"{self.py()} mechatronics {cmd}")
        self.cmd(f"embeddyn mechatronics {cmd}", out, lines=1)
        r.pad_to_voice()
        cs = (WS / "sensors" / "max31875" / "MAX31875.cs").read_text().splitlines()
        self.code_card("sensors/max31875/MAX31875.cs: the Renode model to fill in from the data sheet",
                       "\n".join(cs[:40]))
        self.say("Every place where the data sheet decides is marked TODO data sheet: the identity, the registers, the "
                 "conversion formula.", wait=True)
        drv = (WS / "sensors" / "max31875" / "max31875.c").read_text().splitlines()
        self.code_card("sensors/max31875/max31875.c: the CHSM driver, the steps to identify, configure and measure",
                       "\n".join(drv[:30]))
        self.say("The driver is a table of steps: how to identify the chip, configure it and read a measurement, and a "
                 "function that turns the bytes into degrees. The same table runs on the bench and in firmware.", wait=True)
        self.term("bash: ~/embeddyn-tutorial")
        self.say("<b>sensor try</b> runs the driver against the model, on the bench, without rebuilding Renode.")
        out = self.sh(f"{self.py()} mechatronics sensor try sensors/max31875", timeout=300)
        self.cmd("embeddyn mechatronics sensor try sensors/max31875", out, lines=1)
        r.pad_to_voice()
        self.say("Set a temperature in the model, read it through the driver: the same value. When the facts are in, "
                 "<b>sensor add</b> puts the model into Renode and the driver into CHSM, and the board editor lists the "
                 "chip.", wait=True)
        r.terminal(False)

    def v5_ch4(self):
        r = self.r
        r.chapter("4 · Run your board")
        if not r.js("return document.getElementById('board-editor').classList.contains('hidden')"):
            r.click_el("#be-insert", settle=2.5)
        if not r.js("return document.querySelector('#schematic .sch-node') !== null"):
            self.field("#part-search", "My board")
            r.click_text("#part-list .part .name", "My board", double=True, settle=2.0)
        r.wait_for("return document.querySelector('#schematic .sch-node') !== null", 30)
        self.fit()
        self.say("In the project, the board brings its card, the controls and the serial monitor. Run it.")
        self.set_inspector_project_duration("30")
        if not r.js("return document.getElementById('opt-realtime').checked"):
            r.click_el("#opt-realtime", settle=0.3)
        self.dock_height(520)
        self.run_lab(4.0)
        r.pad_to_voice()
        self.say("The LEDs run round. Press SW1: the chaser turns, and the serial monitor says so.")
        self.hold_switch("SW1", 1.5)
        r.live(4.0, every=0.12)
        if self.board_card():
            self.say("And in 3-D.")
            self.card_button("3-D")
            r.live(5.0, every=0.12)
            self.card_button("2-D")
        self.show_serial()
        r.live(2.5, every=0.2)
        r.pad_to_voice()
        self.stop_run()
        self.term("bash: ~/embeddyn-tutorial")
        self.say("On the command line, <b>board check</b> does what Try in Renode does, and ends with an error code when "
                 "something fails: good for CI.")
        folder = next((p.parent.name for p in (WS / "data" / "boards").glob("*/board.yaml") if p.parent.name.lower() == "my_board"), "my_board")
        out = self.sh(f"{self.py()} mechatronics board check data/boards/{folder} --seconds 1.5", timeout=300)
        self.cmd(f"embeddyn mechatronics board check data/boards/{folder} --seconds 1.5", out, lines=1)
        r.pad_to_voice()
        yaml_text = next((p.read_text() for p in (WS / "data" / "boards").glob("*/board.yaml") if p.parent.name.lower() == "my_board"), "")
        if yaml_text:
            self.code_card(f"data/boards/{folder}/board.yaml: the board as text", yaml_text)
            self.say("And this is the board as text: a text editor and the board editor work on the same file, and it "
                     "goes into version control with the firmware.", wait=True)
        r.terminal(False)

    def v5_end(self):
        self.end_card("From zero to hero", [
            "<span class=k>target find | check</span>: the chip file and a first program on it",
            "A board from scratch: parts, pins, firmware, Try in Renode, board.yaml",
            "<span class=k>sensor new | try</span>: a model and a driver that pass the bench",
            "Your board running in the Lab"],
            "Docs: guides/your-own-board.md, the add-sensor and add-target guides",
            "That is the series: install, the Lab, Arduino parts, STM32 debugging, boards from their files, and your own "
            "hardware. Have fun building.")


VIDEOS = {
    1: ["v1_ch0", "v1_ch1", "v1_ch2", "v1_ch3", "v1_ch4", "v1_end"],
    2: ["v2_ch0", "v2_ch1", "v2_ch2", "v2_ch3", "v2_ch4", "v2_ch5", "v2_end"],
    3: ["v3_ch0", "v3_ch1", "v3_ch2", "v3_ch3", "v3_ch4", "v3_ch5", "v3_end"],
    4: ["v4_ch0", "v4_ch1", "v4_ch2", "v4_ch3", "v4_ch4", "v4_ch5", "v4_end"],
    5: ["v5_ch0", "v5_ch1", "v5_ch2", "v5_ch3", "v5_ch4", "v5_end"],
}
NAMES = {1: "install-and-lab", 2: "arduino-parts", 3: "stm32-debug", 4: "board-scan-to-3d", 5: "own-board-and-chip"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--video", type=int, required=True, choices=sorted(VIDEOS))
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--lab", default="http://127.0.0.1:8771/")
    ap.add_argument("--start", action="store_true", help="start the Lab in the sandbox (and stop it at the end)")
    ap.add_argument("--until", default="")
    ap.add_argument("--only", default="", help="comma-separated chapter methods to run (tests)")
    a = ap.parse_args()
    if not HOME.is_dir():
        sys.exit("TUTVID_HOME: the folder shown as /home/demo (see the README)")
    t = None
    r = None
    try:
        if a.start:
            t0 = ZeroToHero.__new__(ZeroToHero)
            t0.lab_proc = None
            t0.start_lab(int(a.lab.rstrip("/").rsplit(":", 1)[-1]))
        r = Recorder(a.out, dry=a.dry)
        print("narration:", r.voice, flush=True)
        t = ZeroToHero(r, a.lab)
        if a.start:
            t.lab_proc = t0.lab_proc
        steps = a.only.split(",") if a.only else VIDEOS[a.video]
        if a.only and not steps[0].endswith("_ch0"):
            t.reload()                                  # the overlay, without ch0's clean-up
        for name in steps:
            print("==", name, "video t=%.1f" % r.t, flush=True)
            getattr(t, name)()
            t.shot(name)
            if name == a.until:
                break
    except Exception:
        if t:
            t.shot("failure")
        raise
    finally:
        if r:
            r.save_timeline()
            print("video length %.1f s, %d frames, %d clips" % (r.t, len(r.frames), len(r.clips)))
            r.s.quit()
        if t:
            t.stop_lab()
        elif a.start and 't0' in locals():
            t0.stop_lab()


if __name__ == "__main__":
    main()
