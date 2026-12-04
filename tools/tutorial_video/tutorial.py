"""embeddyn Lab video tutorial: from program start to an emulated MSPM0 motor drive with analog current sensing.

Drives a real Lab (and its pin configurator) in headless Firefox through WebDriver, with real pointer and keyboard
actions; terminal scenes show the real output of the commands, run while recording.

    python3 tutorial.py OUT [--dry] [--until CHAPTER] [--lab http://127.0.0.1:8792/]
"""
import argparse, json, os, shutil, subprocess, sys, time
from pathlib import Path

from rec import Recorder

HOME = Path.home()
WS = HOME / "embeddyn-tutorial"                       # the Lab's workspace (cwd)
PROJ = WS / "mspm0-motor"                             # the firmware project made in the video
REPO = Path(os.environ.get("EMBEDDYN_HOME") or Path(__file__).resolve().parents[2])
WORK = Path(os.environ.get("TUTVID_DIR", "/dev/shm/embeddyn-tutvid"))
ASSETS = Path(__file__).resolve().parent / "assets"
ELF = "build/lp_mspm0c1104.elf"

NETLIST = """* Motor current sense for the MSPM0 ADC (PA25): 50 mohm shunt, x5 amplifier around
* mid-rail (1.65 V = 0 A), 1 kohm / 1 uF low-pass (160 Hz) at the ADC pin.
* Input (set by embeddyn each step):  Imot  motor current in A
* Outputs: V(sh) shunt voltage, V(amp) amplifier output, V(adc) the ADC pin
Imot 0 sh dc 0 external
Rsh sh 0 0.05
Bamp amp 0 V = max(0, min(3.3, 1.65 + 5 * V(sh)))
Rf amp adc 1k
Cf adc 0 1u
.end
"""
BINDINGS = """# Signal bindings for circuits/current-sense.cir (backend: ngspice-shared).
bindings:
  - {signal: sense.motor_current, direction: input, current_source: Imot}
  - {signal: sense.shunt, direction: output, vector: "V(sh)", mode: last}
  - {signal: sense.adc, direction: output, vector: "V(adc)", mode: last}
"""
CIRCUIT_OPTIONS = "backend: ngspice-shared\nbindings: bindings/current-sense.yaml\nmax_step: 2.0e-05\n"


def esc(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Tutorial:
    def __init__(self, r: Recorder, lab: str):
        self.r, self.lab = r, lab.rstrip("/") + "/"

    # ---- helpers ---------------------------------------------------------------------------------------------
    def shot(self, name):
        Path(self.r.out / "checks").mkdir(exist_ok=True)
        (self.r.out / "checks" / f"{name}.png").write_bytes(self.r.s.screenshot())

    def aj(self, body, *args):
        """Async JS in the Lab page's own realm, with its modules: `st` (store.state), `ops`, `store`, `A` (args)."""
        code = ("import * as store from '/store.js'; import * as ops from '/ops.js'; const st = store.state; "
                "const A = " + json.dumps(list(args)) + "; const out = (o) => document.documentElement.dataset.tvr = JSON.stringify(o);"
                "(async () => {" + body + "})().then((v) => out({v: v === undefined ? null : v}), (e) => out({e: String(e)}));")
        self.r.s.js("delete document.documentElement.dataset.tvr; const s = document.createElement('script'); s.type = 'module';"
                    "s.textContent = arguments[0]; document.head.appendChild(s); s.remove();", code)
        end = time.time() + 20
        while time.time() < end:
            raw = self.r.s.js("return document.documentElement.dataset.tvr || null")
            if raw:
                result = json.loads(raw)
                if "e" in result:
                    raise RuntimeError(result["e"])
                return result["v"]
            time.sleep(0.05)
        raise TimeoutError(body)

    def ws(self, name):
        self.r.click_el(f'#activity [data-ws="{name}"]', settle=0.6)

    def frame_point(self, css, text=None, frame="#pins-frame"):
        s = self.r.s
        s.frame(None)
        fr = s.js("const r=document.querySelector(arguments[0]).getBoundingClientRect(); return [r.x,r.y,r.width,r.height]", frame)
        s.frame(s.element(frame))
        try:
            p = s.js("""const e=[...document.querySelectorAll(arguments[0])].filter(e=>!arguments[1] || e.textContent.trim().includes(arguments[1]))
                   .find(e=>e.getClientRects().length && e.getBoundingClientRect().width > 0);
                if(!e) return null; e.scrollIntoView({block:'center', inline:'nearest'}); const r=e.getBoundingClientRect();
                return [r.x+r.width/2, r.y+r.height/2]""", css, text)
        finally:
            s.frame(None)
        if p is None:
            raise LookupError(f"{frame} {css} {text}")
        return fr[0] + p[0], fr[1] + p[1]

    def fjs(self, script, *args, frame="#pins-frame"):
        s = self.r.s
        s.frame(None)
        s.frame(s.element(frame))
        try:
            return s.js(script, *args)
        finally:
            s.frame(None)

    def fclick(self, css, text=None, settle=0.35, double=False):
        self.r.click(*self.frame_point(css, text), settle=settle, double=double)

    def fselect(self, css, value):
        self.fclick(css, settle=0.15)
        self.fjs("const x=document.querySelector(arguments[0]); x.value=arguments[1]; x.dispatchEvent(new Event('change',{bubbles:true}))",
                 css, value)
        self.r.key("")                          # Escape closes a native list, if any
        self.r.hold_live(0.6)

    def select(self, css, value):
        self.r.click_el(css, settle=0.15)
        self.r.js("const x=document.querySelector(arguments[0]); x.value=arguments[1]; x.dispatchEvent(new Event('change',{bubbles:true}))",
                  css, value)
        self.r.key("")
        self.r.hold_live(0.5)

    def field(self, css, text, index=0, clear=True, enter=False):
        self.r.click_el(css, index=index, settle=0.1)
        self.r.type(text, clear=clear)
        if enter:
            self.r.key("")
        self.r.hold_live(0.25)

    def ffield(self, css, text, text_match=None, clear=True, enter=False):
        self.fclick(css, text_match, settle=0.1)
        self.r.type(text, clear=clear)
        if enter:
            self.r.key("")
        self.r.hold_live(0.25)

    def node_rect(self, node_id):
        """Screen rectangle of a schematic node: [x, y, w, h]."""
        return self.r.js("""const pin=document.querySelector(`#schematic .pin[data-node="${arguments[0]}"]`);
            const g = pin ? pin.closest('g.sch-node') || pin.parentNode : null; if(!g) return null;
            const r=g.querySelector('rect.body').getBoundingClientRect(); return [r.x,r.y,r.width,r.height]""", node_id)

    def pin_point(self, node_id, port):
        p = self.r.js("""const e=document.querySelector(`#schematic .pin[data-node="${arguments[0]}"][data-port="${arguments[1]}"]`);
            if(!e) return null; const r=e.getBoundingClientRect(); return [r.x+r.width/2, r.y+r.height/2]""", node_id, port)
        if p is None:
            raise LookupError(f"pin {node_id}.{port}")
        return p

    def wire(self, a, b, seconds=0.7):
        """Drag from pin a (node, port) to pin b."""
        self.r.move(*self.pin_point(*a))
        self.r.drag(*self.pin_point(*b), seconds=seconds)
        ok = self.aj("return A[0] && st.graph.wires.some(w => (w.source.node===A[0] && w.source.port===A[1] && w.target.node===A[2] && w.target.port===A[3]) || (w.source.node===A[2] && w.source.port===A[3] && w.target.node===A[0] && w.target.port===A[1]))",
                     a[0], a[1], b[0], b[1])
        if not ok:
            raise RuntimeError(f"no wire {a} -> {b}")

    def node_ids(self):
        return self.aj("return st.graph.nodes.map(n => n.id)")

    def add_part(self, search, name):
        """Search the library, double-click the part: returns the new node id."""
        before = set(self.node_ids())
        self.field("#part-search", search)
        self.r.click_text("#part-list .part .name", name, double=True, settle=0.8)
        after = [n for n in self.node_ids() if n not in before]
        if not after:
            raise RuntimeError(f"part {name} not added")
        return after[0]

    def world(self):
        """Screen position of the world origin (the board's corner) and the scale."""
        v = self.r.js("""const pin=document.querySelector('#schematic .pin[data-node="mspm0c1104"]'); const b=pin.closest('g.sch-node').querySelector('rect.body');
            const r=b.getBoundingClientRect(); return [r.x, r.y, r.width / Number(b.getAttribute('width'))]""")
        bx, by = self.aj("const n = st.graph.nodes.find(n => n.id === 'mspm0c1104'); return [n.x, n.y]")
        return v[0] - bx * v[2], v[1] - by * v[2], v[2]

    def place(self, node_id, wx, wy, seconds=0.6):
        """Drag a node by its header so it lands at world (wx, wy)."""
        ox, oy, k = self.world()
        rx, ry, rw, rh = self.node_rect(node_id)
        grab = (min(40, rw / 3), 6 * k + 2)
        self.r.move(rx + grab[0], ry + grab[1])
        self.r.drag(ox + wx * k + grab[0], oy + wy * k + grab[1], seconds=seconds)

    def fit(self):
        self.r.click_el("#btn-fit", settle=0.5)

    def dock_height(self, height, seconds=0.6):
        x, y, w, h = self.r.rect("#dock .resize")
        self.r.move(x + w / 2, y + h / 2)
        self.r.drag(x + w / 2, 900 - height, seconds=seconds)

    def inspector_field(self, label):
        return self.r.js("""const want=arguments[0].toLowerCase();
            const rows=[...document.querySelectorAll('#inspector .field, #inspector tr')].filter(r=>r.querySelector('input,select,textarea'));
            const name=(r)=>(r.querySelector('span, td')||r).textContent.trim().toLowerCase();
            const row=rows.find(r=>name(r)===want) || rows.find(r=>name(r).startsWith(want));
            const i=row && row.querySelector('input,select,textarea'); if(!i) return null; i.scrollIntoView({block:'nearest'});
            const r=i.getBoundingClientRect(); return [r.x+r.width/2, r.y+r.height/2]""", label)

    def set_inspector(self, label, text, enter=True):
        p = self.inspector_field(label)
        if p is None:
            raise LookupError(f"inspector field {label}")
        self.r.click(*p, settle=0.1)
        self.r.type(text, clear=True)
        self.r.key("" if enter else "")   # Enter or Tab commits
        self.r.hold_live(0.3)

    def terminal(self, title="bash"):
        self.r.terminal(True, title)

    def run(self, cmd, cwd, env=None, timeout=600):
        e = dict(os.environ)
        e.update(env or {})
        p = subprocess.run(["bash", "-lc", cmd], cwd=cwd, env=e, capture_output=True, text=True, timeout=timeout)
        return (p.stdout + p.stderr).replace(str(HOME), "~")

    def code_card(self, title, text, note=""):
        """An editor-like card with a file's content (the terminal card, titled with the file)."""
        self.r.terminal(True, title)
        self.r.js("document.getElementById('tv-term-text').innerHTML = arguments[0]",
                  f"<span class=d>{esc(note)}</span>\n" + esc(text) if note else esc(text))
        self.r.snap(0.3)

    # ---- chapters --------------------------------------------------------------------------------------------
    def ch0_title(self):
        r = self.r
        r.open(self.lab)
        r.card("""<h1>embeddyn Lab: firmware to a working motor drive</h1>
          <h2>From program start to an emulated MSPM0 board driving a DC motor, with analog current sensing</h2>
          <ol><li>Start the Lab</li><li>Build a <span class=k>firmware component</span> from zero (Component builder)</li>
          <li>Make a <span class=k>bare-metal project</span> in the pin configurator; build it; run it in <span class=k>Renode</span></li>
          <li>Add <span class=k>analog electronics</span> (an ngspice circuit) and <span class=k>actuators</span> (motor, drivetrain), wire them</li>
          <li><span class=k>Analyse</span> the signals: oscilloscope, multimeter, replay, console, breadboard, CSV</li></ol>""")
        r.chapter("")
        r.say("This tutorial goes from starting embeddyn Lab to an emulated microcontroller that drives a DC motor "
              "and measures its current through an analog circuit.", wait=True)
        r.say("Five steps: start the Lab, define a firmware component, make a bare-metal project with the pin configurator, "
              "add the analog electronics and the actuators, then analyse the signals.", wait=True)
        r.card("")

    def ch1_start(self):
        r = self.r
        r.chapter("1 · Start the Lab")
        self.terminal("bash: ~/embeddyn")
        r.say("Start the Lab from the repository with <b>./run.sh</b>. The first run makes a Python environment; "
              "later runs start at once and open the browser.")
        r.term_type("./run.sh")
        r.term_out("\n== Checking prerequisites ==\nPython 3.12.3\n\n== Starting embeddyn Lab ==\n"
                   "embeddyn Lab on http://127.0.0.1:8710/  (Ctrl+C to stop)")
        r.pad_to_voice()
        r.say("Once per computer, record where Renode and the Arm toolchain are. <b>devboards user-env</b> writes them to "
              "<b>~/.config/embeddyn/env.sh</b>, which run.sh loads.")
        env_out = self.run(f'. ~/.config/embeddyn/env.sh; XDG_CONFIG_HOME={WORK}/xdgcfg '
                           '.venv/bin/python -m embeddyn.mechatronics.devboards user-env --renode "$RENODE_BIN"', REPO)
        env_out = env_out.replace(f"{WORK}/xdgcfg", "~/.config")
        r.term_type("python -m embeddyn.mechatronics.devboards user-env --renode ~/renode/renode")
        r.term_out(env_out)
        r.pad_to_voice()
        r.terminal(False)
        r.snap(0.4)
        r.say("This is the Lab. On the left, the workspaces: Design, Monitor, RF, Firmware, Emulation, Catalog, "
              "Component builder, Pins and Logs.")
        r.highlight(r.rect("#activity"))
        r.pad_to_voice()
        r.say("Design has the part library, the schematic, the inspector on the right and the instrument dock below.")
        r.highlight(r.rect("#library"))
        r.hold(1.2)
        r.highlight(r.rect("#schematic"))
        r.hold(1.2)
        r.highlight(r.rect("#dock"))
        r.pad_to_voice()
        r.say("The status bar shows the tools it found: Renode, OpenOCD, gdb.")
        r.highlight(r.rect("#statusbar"))
        r.pad_to_voice()
        r.highlight(None)

    def ch2_builder(self):
        r = self.r
        r.chapter("2 · A firmware component from zero")
        r.say("First, a firmware component of our own, in the <b>Component builder</b>: a soft-start ramp that "
              "limits how fast the motor's duty cycle may change.")
        self.ws("builder")
        r.pad_to_voice()
        r.click_el("#bd-new", settle=0.5)
        r.say("<b>New</b> gives an empty part. Give it an ID, a name, a category and the domain <b>firmware</b>.")
        self.field("#bd-id", "soft_start")
        self.field("#bd-name", "Soft-start ramp")
        self.select("#bd-domain", "firmware")
        r.pad_to_voice()
        r.say("The firmware domain makes an equation model, a software block. The note says how to run a real "
              "binary instead: a dev board with its firmware, which we do next.")
        r.highlight(r.rect("#bd-firmware-hint"))
        r.pad_to_voice()
        r.highlight(None)
        self.field("#bd-description", "Rate-limits a PWM duty command, so the motor never sees a step")
        r.say("Pins: one input, the duty command, and one output, the duty.")
        self.field("#bd-inputs input[data-key=name]", "duty_cmd")
        self.field("#bd-outputs input[data-key=name]", "duty")
        r.pad_to_voice()
        r.say("A parameter: <b>rate</b>, the largest change per second, 2.")
        self.field("#bd-params input[data-key=name]", "rate")
        self.field("#bd-params input[data-key=value]", "2")
        self.field("#bd-params input[data-key=unit]", "1/s")
        r.pad_to_voice()
        r.say("A state <b>d</b> with its derivative: follow the command, but never faster than the rate. "
              "The builder integrates it with Runge-Kutta.")
        r.click_el("#bd-states .bd-add", settle=0.3)
        self.field("#bd-states input[data-key=name]", "d")
        self.field("#bd-states input[data-key=derivative]", "clamp((duty_cmd - d) / 0.005, -rate, rate)")
        r.pad_to_voice()
        r.say("The output equation: the duty is the state, kept between 0 and 1.")
        self.field("#bd-equations input", "clamp(d, 0, 1)")
        r.pad_to_voice()
        r.say("<b>Test</b> runs the part alone: a step of the command to 1 gives a ramp that takes half a second.")
        self.field("#bd-test-inputs input", "1")
        r.click_el("#bd-test", settle=1.2)
        r.highlight(r.rect(".bd-plot-wrap"))
        r.pad_to_voice()
        r.highlight(None)
        r.say("<b>Save part</b> puts it in the parts folder and in the Design library, under My parts.")
        r.click_el("#bd-save", settle=1.0)
        r.pad_to_voice()
        self.ws("design")
        self.field("#part-search", "soft")
        r.highlight(r.rect("#part-list"))
        r.hold(1.5)
        r.highlight(None)
        self.field("#part-search", "", clear=True)
        self.shot("ch2_end")

    def ch3_pins(self):
        r = self.r
        r.chapter("3 · Pinout and bare-metal project")
        r.say("Now the real firmware. Open <b>Pins</b> and start the pin configurator: it runs next to the Lab.")
        self.ws("pins")
        r.click_el("#pins-start", settle=1.0)
        r.wait_for("return document.getElementById('pins-state').textContent.trim()==='running' && document.getElementById('pins-frame').src.startsWith('http')", 60)
        time.sleep(3)
        r.hold_live(1.0)
        r.pad_to_voice()
        r.say("Choose the <b>Pin Configurator</b> workspace and the board: MSPM0C1104, 20-pin VSSOP.")
        self.fselect("#appTabSelect", "configurator")
        self.fselect("#boardSelect", "lp_mspm0c1104")
        r.pad_to_voice()
        r.say("Switch on the peripherals the firmware uses: UART 0 for the console, timer A0 for the PWM, and the ADC.")
        for periph in ("uart0", "tima0", "adc0"):
            self.fclick(f'.periph-toggle[data-periph="{periph}"]', settle=0.4)
        r.pad_to_voice()
        pins = [
            ("17", "GPIOA22", "LED1", [], "PA22: GPIO, an output for LED 1."),
            ("12", "GPIOA16", "S1", ["#propPullUp", "#propInputEn"], "PA16: GPIO input with pull-up, the S1 button."),
            ("13", "UART0_TX", None, [], "PA17 and PA18: UART 0 transmit and receive, the console."),
            ("14", "UART0_RX", None, [], None),
            ("8", "TIMA0_CCP0", "PWM", [], "PA2: timer A0 capture-compare 0, the PWM that drives the motor."),
            ("20", "ADC0_CH2", "ISENSE", [], "PA25: ADC channel 2. It will read the motor current."),
        ]
        for pin, function, name, props, line in pins:
            if line:
                r.say(line)
            self.fclick(f'.pin-pad[data-pin="{pin}"]', settle=0.4)
            self.fclick(".af-list li", function, settle=0.4)
            for prop in props:
                self.fclick(prop, settle=0.3)
                if not self.fjs("return document.querySelector(arguments[0]).checked", prop):
                    raise RuntimeError(f"{prop} not checked")
            if name:
                self.ffield("#pinCustomName", name, enter=True)
            r.pad_to_voice(0.1)
        self.shot("ch3_pins")
        r.say("The used-pins table lists the pinout, and the health check stays clean: no conflicts.")
        r.hold(2.0)
        r.pad_to_voice()
        r.say("Save the pinout as a project file in the firmware folder, so you can reopen and change it later.")
        self.fclick("#btnSaveProject", settle=0.6)
        self.ffield("#projectFilePath", str(PROJ / "lp_mspm0c1104.zpinproj"))
        self.fclick("#btnConfirmSaveProject", settle=1.0)
        r.pad_to_voice()
        r.say("<b>Generate Files</b>, then the <b>Files</b> tab: next to Zephyr, Arduino and PlatformIO there is a "
              "bare-metal target, an MSPM0 SDK DriverLib project with CMake.")
        self.fclick("button", "Generate Files", settle=1.5)
        self.fclick(".output-tab, .output-tabs button, [data-output-tab]", "Files", settle=0.8)
        r.pad_to_voice()
        r.say("Scope <b>Full project</b> writes main.c and the CMake files too; later, after a pinout change, "
              "<b>Init code only</b> rewrites just the setup. Enter the folder and <b>Save to folder</b>.")
        self.ffield("#baremetalOutputPath", str(PROJ))
        self.fclick("#baremetalSaveBtn", settle=1.5)
        self.shot("ch3_saved")
        r.pad_to_voice()
        r.say("Here is the generated setup code: clocks, pins, UART, timer and ADC, with the names you gave.")
        self.fclick("#outputFilesList *", "ti_msp_dl_config.h", settle=1.0)
        r.pad_to_voice()

    def ch4_emulation(self):
        r = self.r
        r.chapter("4 · Build and run it in Renode")
        r.say("On the left, <b>Firmware project: emulation setup</b> makes the project debuggable in Renode and "
              "runnable in the Lab. Board, folder, ELF and pinout, then <b>Set up</b>.")
        self.select("#emu-board", "lp_mspm0c1104")
        self.field("#emu-project", str(PROJ))
        self.field("#emu-elf", ELF)
        self.field("#emu-pinout", "lp_mspm0c1104.zpinproj")
        r.click_el("#emu-run", settle=1.5)
        r.highlight(r.rect("#emu-report"))
        r.pad_to_voice()
        r.say("It wrote env.sh with this computer's tool paths, build.sh, debug.sh, gdb.sh, the VS Code tasks and "
              "cortex-debug launch, and lab.yaml, the Lab project made from the pinout.")
        r.pad_to_voice()
        r.highlight(None)
        # the application
        shutil.copy(ASSETS / "main.c", PROJ / "main.c")
        src = (PROJ / "main.c").read_text().splitlines()
        start = next(i for i, l in enumerate(src) if "int main(void)" in l)
        self.code_card("main.c: the application (yours: an init-only export never touches it)",
                       "\n".join(src[start:start + 36]))
        r.say("Write the application in <b>main.c</b>: it sweeps the PWM duty, reads the ADC and prints the motor "
              "current in milliamps. The pin names come from the generated header.", wait=True)
        self.terminal("bash: ~/embeddyn-tutorial/mspm0-motor")
        r.say("Build it with <b>./build.sh</b>: CMake and the Arm GCC from env.sh.")
        out = self.run("./build.sh 2>&1 | tail -n 12", PROJ, timeout=600)
        r.term_type("./build.sh", prompt="mspm0-motor$ ")
        r.term_out(out, lines_per_frame=2)
        size = self.run(f"ls -l {ELF} | awk '{{print $5, $9}}'; arm-none-eabi-size {ELF} 2>/dev/null || "
                        f". ./env.sh; \"$ARM_GCC_PATH/arm-none-eabi-size\" {ELF}", PROJ)
        r.term_type(f"arm-none-eabi-size {ELF}", prompt="mspm0-motor$ ")
        r.term_out(size)
        r.pad_to_voice()
        r.say("For source-level debugging, open the folder in VS Code and press F5: cortex-debug attaches to "
              "Renode's GDB server. Tutorial 13 shows that part.", wait=True)
        r.terminal(False)
        r.say("<b>Open lab.yaml</b> loads the board with this ELF, its LED, button and console, and the pinout's "
              "parts: a slider for the ADC input and a gauge for the PWM duty.")
        r.click_el("#emu-open", settle=2.5)
        r.wait_for("return document.querySelector('#schematic .sch-node') !== null", 20)
        r.hold_live(1.0)
        r.pad_to_voice()
        self.shot("ch4_lab")
        r.say("Set the run to 8 seconds in the project settings, then <b>Run</b>. Renode starts the MCU with our firmware.")
        self.set_inspector("duration", "8")
        r.click_el("#btn-run", settle=0.5)
        r.wait_for("return /running/i.test(document.getElementById('sim-status').textContent)", 90)
        r.live(4.0, every=0.12)
        r.say("LED 1 blinks, the gauge follows the PWM sweep. Drag the ISENSE slider: the firmware reads the voltage "
              "through the ADC.")
        slider = r.js("const e=document.querySelector('#instrument-grid input[type=range]'); if(!e) return null; e.scrollIntoView({block:'center'}); const b=e.getBoundingClientRect(); return [b.x,b.y,b.width,b.height]")
        if slider:
            x, y, w, h = slider
            r.move(x + w * 0.5, y + h / 2)
            r.drag(x + w * 0.85, y + h / 2, seconds=1.0)
        r.live(3.0, every=0.12)
        r.click_el('#dock-tabs [data-dock="console"]', settle=0.5)
        r.say("The <b>Console</b> tab shows the firmware's UART output.")
        r.live(4.0, every=0.15)
        r.wait_for("return !/running/i.test(document.getElementById('sim-status').textContent)", 120)
        r.pad_to_voice()
        r.click_el('#dock-tabs [data-dock="instruments"]', settle=0.4)
        self.shot("ch4_run")

    def ch5_circuit(self):
        r = self.r
        r.chapter("5 · Analog electronics and actuators")
        r.say("Now the hardware around the MCU: a soft-start, a DC motor on a drivetrain, a supply, and an analog "
              "current-sense circuit feeding the ADC.", wait=True)
        # the circuit files
        (PROJ / "circuits").mkdir(exist_ok=True)
        (PROJ / "bindings").mkdir(exist_ok=True)
        (PROJ / "circuits" / "current-sense.cir").write_text(NETLIST)
        (PROJ / "bindings" / "current-sense.yaml").write_text(BINDINGS)
        self.code_card("circuits/current-sense.cir: the analog front end, simulated by ngspice", NETLIST)
        r.say("The analog part is a SPICE netlist: a 50 milliohm shunt, a gain-of-5 amplifier around mid-rail, so "
              "0 amps is 1.65 volts, and an RC low-pass at the ADC pin.", wait=True)
        self.code_card("bindings/current-sense.yaml: which nodes the Lab drives and reads", BINDINGS)
        r.say("The bindings file says what the Lab sets each step, the motor current into the shunt, and which "
              "voltages it reads back.", wait=True)
        r.terminal(False)
        self.dock_height(150)
        r.say("Remove the ISENSE slider: the circuit drives that ADC input from now on.")
        ids = self.node_ids()
        slider = next(n for n in ids if "isense" in n.lower() and n != "mspm0c1104")
        rx, ry, rw, rh = self.node_rect(slider)
        r.click(rx + rw / 2, ry + 10, settle=0.4)
        r.key("")                                # Delete
        r.hold_live(0.6)
        if slider in self.node_ids():
            self.aj("ops.deleteNode(A[0]); store.emit('selection');", slider)
            r.hold_live(0.4)
        r.pad_to_voice()
        self.fit()
        names = {}
        r.say("Add the parts from the library: search, then double-click. First our soft-start ramp, then the DC motor "
              "and the drivetrain.")
        names["soft"] = self.add_part("soft", "Soft-start ramp")
        names["motor"] = self.add_part("motor", "DC motor (armature)")
        names["drive"] = self.add_part("drivetrain", "Geared drivetrain")
        r.pad_to_voice()
        r.say("A slider as the motor supply, and the SPICE circuit.")
        names["supply"] = self.add_part("slider", "Slider / potentiometer")
        names["circuit"] = self.add_part("spice", "SPICE circuit")
        r.pad_to_voice()
        self.names = names
        self.layout_parts()
        r.say("Point the SPICE part at the netlist and its bindings: the model field, then the options. Its pins "
              "appear: the motor current in, the shunt and ADC voltages out.")
        rx, ry, rw, rh = self.node_rect(names["circuit"])
        r.click(rx + rw / 2, ry + 10, settle=0.5)
        self.set_inspector("model", "circuits/current-sense.cir")
        area = r.js("const a=document.querySelector('#inspector textarea'); a.scrollIntoView({block:'center'}); const b=a.getBoundingClientRect(); return [b.x+b.width/2,b.y+b.height/2]")
        r.click(*area, settle=0.2)
        r.type(CIRCUIT_OPTIONS, clear=True)
        r.click_text("#inspector button", "Apply options", settle=1.0)
        r.pad_to_voice()
        self.shot("ch5_circuit")
        r.say("Set the supply slider to 0 to 12 volts, starting at 12.")
        rx, ry, rw, rh = self.node_rect(names["supply"])
        r.click(rx + rw / 2, ry + 10, settle=0.5)
        for label, value in (("maximum", "12"), ("value", "12"), ("unit", "V")):
            if self.inspector_field(label):
                self.set_inspector(label, value)
        r.pad_to_voice()
        r.say("The drivetrain: a light rotor and load, with viscous load friction.")
        rx, ry, rw, rh = self.node_rect(names["drive"])
        r.click(rx + rw / 2, ry + 10, settle=0.5)
        for label, value in (("motor_inertia", "0.0005"), ("load_inertia", "0.02"), ("load_damping", "0.2")):
            self.set_inspector(label, value)
        r.pad_to_voice()
        self.wiring()

    def layout_parts(self):
        """A second row under the board, in signal-flow order."""
        n = self.names
        self.place(n["soft"], -240, 320)
        self.place(n["supply"], -240, 440)
        self.place(n["motor"], 60, 320)
        self.place(n["drive"], 380, 320)
        self.place(n["circuit"], 60, 520)
        self.fit()

    def wiring(self):
        r, n = self.r, self.names
        r.say("Wire output pins, on the right of a part, to input pins on the left. The PWM duty goes into the "
              "soft-start, its output into the motor.")
        self.wire(("mspm0c1104", self.board_port("pwm")), (n["soft"], "duty_cmd"))
        self.wire((n["soft"], "duty"), (n["motor"], "duty"))
        r.pad_to_voice()
        r.say("The slider is the supply voltage.")
        self.wire((n["supply"], "value"), (n["motor"], "supply"))
        r.pad_to_voice()
        r.say("Motor torque drives the drivetrain; the motor speed comes back as the back-EMF input.")
        self.wire((n["motor"], "torque"), (n["drive"], "motor_torque"))
        self.wire((n["drive"], "motor_speed"), (n["motor"], "speed"))
        r.pad_to_voice()
        r.say("The motor current flows through the shunt in the circuit, and the circuit's ADC voltage goes to the "
              "MCU's ISENSE input.")
        self.wire((n["motor"], "current"), (n["circuit"], "sense.motor_current"))
        self.wire((n["circuit"], "sense.adc"), ("mspm0c1104", self.board_port("isense")))
        r.pad_to_voice()
        self.shot("ch5_wired")

    def board_port(self, key):
        return self.aj("return st.graph.nodes.find(n => n.id === 'mspm0c1104').ports.find(p => (p.signal || '').endsWith('.' + A[0])).name", key)

    def ch6_instruments(self):
        r, n = self.r, self.names
        r.chapter("6 · Instruments and analysis")
        r.say("To see the signals, add instruments: an oscilloscope with four channels, a multimeter, and a 3-D motor "
              "shaft.")
        n["scope"] = self.add_part("oscilloscope", "Oscilloscope")
        n["dmm"] = self.add_part("multimeter", "Multimeter")
        n["shaft"] = self.add_part("motor shaft", "Motor shaft")
        self.place(n["scope"], 720, 320)
        self.place(n["dmm"], 720, 480)
        self.place(n["shaft"], 720, 580)
        self.fit()
        r.pad_to_voice()
        r.say("Scope channel A: the PWM duty from the firmware. B: after the soft-start. C: the motor current. "
              "D: the voltage at the ADC pin.")
        self.wire(("mspm0c1104", self.board_port("pwm")), (n["scope"], "A"))
        self.wire((n["soft"], "duty"), (n["scope"], "B"))
        self.wire((n["motor"], "current"), (n["scope"], "C"))
        self.wire((n["circuit"], "sense.adc"), (n["scope"], "D"))
        r.pad_to_voice()
        r.say("The multimeter reads the motor speed; the shaft turns with the drivetrain angle.")
        self.wire((n["drive"], "motor_speed"), (n["dmm"], "A"))
        self.wire((n["drive"], "motor_angle"), (n["shaft"], "angle"))
        r.pad_to_voice()
        self.shot("ch6_wired")
        r.say("<b>Check</b> validates the project, <b>Save</b> writes lab.yaml.")
        r.click_el("#btn-validate", settle=1.5)
        r.click_el("#btn-save", settle=1.0)
        r.pad_to_voice()
        self.dock_height(430)
        r.say("Run. The firmware's PWM sweeps up, the soft-start passes it on, the motor accelerates, and its current "
              "comes back through the analog circuit to the ADC.")
        r.click_el("#btn-run", settle=0.5)
        r.wait_for("return /running/i.test(document.getElementById('sim-status').textContent)", 90)
        r.live(6.0, every=0.12)
        r.say("When the firmware's sweep wraps from 100 to 0 percent, the soft-start ramps the duty down over half a "
              "second. The motor briefly regenerates: the current goes negative, the ADC voltage dips below 1.65.")
        r.live(7.0, every=0.12)
        r.say("Drag the supply down while it runs: speed and current follow.")
        slider = r.js("""const e=[...document.querySelectorAll('#instrument-grid input[type=range]')].pop(); if(!e) return null; e.scrollIntoView({block:'center'});
                         const b=e.getBoundingClientRect(); return [b.x,b.y,b.width,b.height]""")
        if slider:
            x, y, w, h = slider
            r.move(x + w * 0.98, y + h / 2)
            r.drag(x + w * 0.5, y + h / 2, seconds=1.2)
        r.live(6.0, every=0.12)
        r.say("The 3-D view shows the shaft turning.")
        r.click_el('#view-tabs [data-view="split"]', settle=0.6)
        r.live(5.0, every=0.12)
        self.shot("ch6_split")
        r.wait_for("return !/running/i.test(document.getElementById('sim-status').textContent)", 300)
        r.click_el('#view-tabs [data-view="schematic"]', settle=0.6)
        r.pad_to_voice()
        self.shot("ch6_run")
        r.say("After the run, the <b>replay</b> slider scrubs through the recorded signals; the scope, the meters "
              "and the live values on the pins follow it.")
        x, y, w, h = r.rect("#time-cursor")
        r.move(x + w * 0.99, y + h / 2)
        r.drag(x + w * 0.35, y + h / 2, seconds=2.5)
        r.hold_live(0.6)
        r.pad_to_voice()
        r.say("The <b>Console</b> has the firmware's own measurement: the current it computed from the ADC reading, "
              "in milliamps.")
        r.click_el('#dock-tabs [data-dock="console"]', settle=0.6)
        r.pad_to_voice()
        r.hold(1.5)
        r.click_el('#dock-tabs [data-dock="instruments"]', settle=0.4)
        r.say("The <b>Breadboard</b> view lays the SPICE circuit out as a prototype, with the values of the run on "
              "its nodes.")
        r.click_el('#view-tabs [data-view="breadboard"]', settle=2.0)
        r.pad_to_voice()
        self.shot("ch6_breadboard")
        r.hold(2.0)
        r.click_el('#view-tabs [data-view="schematic"]', settle=0.6)
        r.say("<b>CSV</b> exports every signal of the run for your own analysis tools.")
        r.highlight(r.rect("#btn-csv"))
        r.pad_to_voice()
        r.highlight(None)

    def ch7_end(self):
        r = self.r
        r.chapter("")
        r.card("""<h1>What you built</h1><ul>
          <li><span class=k>soft_start</span>: a firmware component from the Component builder (My parts)</li>
          <li><span class=k>mspm0-motor/</span>: pinout (.zpinproj), DriverLib CMake project, env.sh, debug.sh, VS Code launch</li>
          <li><span class=k>lab.yaml</span>: MSPM0C1104 in Renode + soft-start + DC motor + drivetrain + ngspice current sense</li>
          <li>Instruments: oscilloscope, multimeter, 3-D shaft; replay, console, breadboard, CSV</li></ul>
          <h2>Next: tutorial 13 (cortex-debug in VS Code), docs/reference/lab.md</h2>""")
        r.say("That is the whole path: a firmware component, a bare-metal project from a pinout, the real firmware in "
              "Renode, analog electronics and actuators around it, and the signals to analyse.", wait=True)
        r.hold(1.5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--lab", default="http://127.0.0.1:8792/")
    ap.add_argument("--until", default="ch7_end")
    a = ap.parse_args()
    r = Recorder(a.out, dry=a.dry)
    t = Tutorial(r, a.lab)
    try:
        for name in ("ch0_title", "ch1_start", "ch2_builder", "ch3_pins", "ch4_emulation", "ch5_circuit",
                     "ch6_instruments", "ch7_end"):
            print("==", name, "video t=%.1f" % r.t, flush=True)
            getattr(t, name)()
            if name == a.until:
                break
    except Exception:
        try:
            t.shot("failure")
        finally:
            raise
    finally:
        r.save_timeline()
        print("video length %.1f s, %d frames, %d clips" % (r.t, len(r.frames), len(r.clips)))


if __name__ == "__main__":
    main()
