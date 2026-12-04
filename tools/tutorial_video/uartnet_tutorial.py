"""embeddyn video tutorial: a UART network of 124 emulated MSPM0C1104 nodes, built up from a pinout.

Pinout and bare-metal project in the pin configurator, one firmware for every node, the network file, a run of 124
nodes with the line monitor, a new build deployed to every node in one step, VS Code tasks, the network in the Lab
with its frames in the Analyzer. Terminal scenes show the real output of the commands, run while recording; long
waits (Renode loading 124 nodes, a poll round) are shown as a time-lapse.

    python3 uartnet_tutorial.py OUT [--dry] [--until CHAPTER] [--lab http://127.0.0.1:8792/]
"""
import argparse, os, re, shutil, subprocess, time
from pathlib import Path

from rec import Recorder
from tutorial import HOME, REPO, WS, Tutorial, esc

PROJ = WS / "uartnet-demo"
EXAMPLE = REPO / "examples" / "mechatronics" / "firmware" / "mspm0c1104-uartnet"
PY = REPO / ".venv" / "bin" / "python"
UARTNET = f"{PY} -m embeddyn.mechatronics.uartnet"
SHOWN = "python -m embeddyn.mechatronics.uartnet"
PROMPT = "uartnet-demo$ "


def section(text, start, stop):
    """Lines of `text` from the first line containing `start` up to (not including) the first after it with `stop`."""
    lines = text.splitlines()
    a = next(i for i, l in enumerate(lines) if start in l)
    b = next((i for i in range(a + 1, len(lines)) if stop and stop in lines[i]), len(lines))
    return "\n".join(lines[a:b])


class NetTutorial(Tutorial):
    def __init__(self, r, lab):
        super().__init__(r, lab)
        self.net = None                                  # the running `uartnet run`
        self.net_out = PROJ / ".uartnet" / "run.out"
        self.net_seen = 0

    # ---- helpers ---------------------------------------------------------------------------------------------
    def sh(self, cmd, timeout=600):
        return self.run(f". ./env.sh 2>/dev/null; {cmd}", PROJ, timeout=timeout)

    def shown(self, cmd):
        return cmd.replace(UARTNET, SHOWN)

    def net_start(self):
        self.net_out.parent.mkdir(exist_ok=True)
        self.net = subprocess.Popen(["bash", "-c", f". ./env.sh 2>/dev/null; exec {UARTNET} run uartnet.yaml "
                                     "--log .uartnet/frames.jsonl"], cwd=PROJ, stdout=open(self.net_out, "w"),
                                    stderr=subprocess.STDOUT, start_new_session=True)
        self.net_seen = 0

    def net_lines(self):
        if not self.net_out.exists():
            return []
        lines = self.net_out.read_text(errors="replace").splitlines()
        new, self.net_seen = lines[self.net_seen:], len(lines)
        return [l.replace(str(HOME), "~") for l in new]

    def follow(self, until, timeout, hold=0.35, every=1):
        """Show the run's new status lines as they come (time-lapse: each line `hold` s) until `until(line)`."""
        end, n = time.time() + timeout, 0
        while time.time() < end:
            lines = self.net_lines()
            for line in lines:
                n += 1
                if n % every == 0 or until(line):
                    self.r.term_out(short(line), lines_per_frame=1)
                    self.r.hold(hold)
                if until(line):
                    return line
            if self.net.poll() is not None:
                raise RuntimeError("uartnet run ended: " + self.net_out.read_text()[-2000:])
            time.sleep(0.3)
        raise TimeoutError("network status")

    def net_stop(self):
        if self.net and self.net.poll() is None:
            self.sh(f"{UARTNET} stop uartnet.yaml")
            try:
                self.net.wait(30)
            except subprocess.TimeoutExpired:
                os.killpg(self.net.pid, 9)
        self.net = None

    def caption_top(self, on):
        """Captions at the top of the picture, off the instrument dock."""
        self.r.js("const c=document.getElementById('tv-cap'); c.style.bottom=arguments[0]?'auto':'72px'; c.style.top=arguments[0]?'64px':'auto';", on)

    def timelapse(self, done, seconds_per_frame=0.5, every=2.0, timeout=600):
        """A sped-up recording of a slow page: a frame every `every` s of real time, shown `seconds_per_frame`."""
        end = time.time() + timeout
        while time.time() < end:
            self.r.snap(seconds_per_frame)
            if self.r.js(done):
                return
            time.sleep(0 if self.r.dry else every)
        raise TimeoutError(done)

    # ---- chapters --------------------------------------------------------------------------------------------
    def ch0_title(self):
        r = self.r
        r.open(self.lab)
        r.card("""<h1>embeddyn: a UART network of 124 MCUs</h1>
          <h2>124 emulated MSPM0C1104 boards on one line, one firmware, a line monitor, and one-step deploy</h2>
          <ol><li>A <span class=k>pinout</span> and a bare-metal project in the pin configurator</li>
          <li><span class=k>One firmware</span> for every node: the address comes from a configuration word</li>
          <li>The <span class=k>network file</span>: board, node count, firmware, line</li>
          <li><span class=k>Run and monitor</span> 124 nodes in Renode</li>
          <li>Change the code and <span class=k>deploy to every node</span> in one step; VS Code tasks</li>
          <li>The network in the <span class=k>Lab</span>: every frame decoded in the Analyzer</li></ol>""")
        r.chapter("")
        r.say("This tutorial builds a network of 124 emulated microcontrollers on one UART line, like an RS-485 bus, "
              "all running the same firmware.", wait=True)
        r.say("We start from a pinout, write one firmware for every node, describe the network, run and monitor it, "
              "deploy a new build to all nodes in one step, and look at the frames in the Lab.", wait=True)
        r.card("")

    def ch1_pins(self):
        r = self.r
        r.chapter("1 · Pinout and bare-metal project")
        r.say("Every node is an LP-MSPM0C1104. In <b>Pins</b>, start the pin configurator.")
        self.ws("pins")
        r.click_el("#pins-start", settle=1.0)
        r.wait_for("return document.getElementById('pins-state').textContent.trim()==='running' && document.getElementById('pins-frame').src.startsWith('http')", 60)
        time.sleep(0 if r.dry else 3)
        r.hold_live(1.0)
        r.pad_to_voice()
        r.say("Pin Configurator workspace, board MSPM0C1104. The network needs UART 0 only, plus an LED.")
        self.fselect("#appTabSelect", "configurator")
        self.fselect("#boardSelect", "lp_mspm0c1104")
        self.fclick('.periph-toggle[data-periph="uart0"]', settle=0.4)
        r.pad_to_voice()
        pins = [
            ("13", "UART0_TX", None, "PA17 and PA18: UART 0, the network line. Every node's TX and RX sit on the same wire."),
            ("14", "UART0_RX", None, None),
            ("17", "GPIOA22", "LED1", "PA22: LED 1, toggled on every frame the node sends."),
        ]
        for pin, function, name, line in pins:
            if line:
                r.say(line)
            self.fclick(f'.pin-pad[data-pin="{pin}"]', settle=0.4)
            self.fclick(".af-list li", function, settle=0.4)
            if name:
                self.ffield("#pinCustomName", name, enter=True)
            r.pad_to_voice(0.1)
        self.shot("ch1_pins")
        r.say("Save the pinout in the project folder, <b>uartnet-demo</b>.")
        self.fclick("#btnSaveProject", settle=0.6)
        self.ffield("#projectFilePath", str(PROJ / "lp_mspm0c1104.zpinproj"))
        self.fclick("#btnConfirmSaveProject", settle=1.0)
        r.pad_to_voice()
        r.say("<b>Generate Files</b>, <b>Files</b>, the bare-metal target with scope <b>Full project</b>, and "
              "<b>Save to folder</b>: a DriverLib project with CMake.")
        self.fclick("button", "Generate Files", settle=1.5)
        self.fclick(".output-tab, .output-tabs button, [data-output-tab]", "Files", settle=0.8)
        self.ffield("#baremetalOutputPath", str(PROJ))
        self.fclick("#baremetalSaveBtn", settle=1.5)
        r.pad_to_voice()
        r.say("Then <b>Set up</b> for emulation: env.sh with this computer's Renode and Arm GCC, build.sh, and the "
              "VS Code files.")
        self.select("#emu-board", "lp_mspm0c1104")
        self.field("#emu-project", str(PROJ))
        self.field("#emu-elf", "build/lp_mspm0c1104.elf")
        self.field("#emu-pinout", "lp_mspm0c1104.zpinproj")
        r.click_el("#emu-run", settle=1.5)
        r.highlight(r.rect("#emu-report"))
        r.pad_to_voice()
        r.highlight(None)
        self.shot("ch1_setup")

    def ch2_firmware(self):
        r = self.r
        r.chapter("2 · One firmware for every node")
        if not r.dry:
            shutil.copy(EXAMPLE / "main.c", PROJ / "main.c")
        src = (EXAMPLE / "main.c").read_text()
        self.code_card("main.c: the frame and the node address", section(src, "Frame:", "*/") + "\n\n"
                       + section(src, "#define FW_VERSION", "enum {"))
        r.say("One binary runs on every node. A frame is a start byte, addressee, sender, length, a command and a "
              "CRC-8. Node 1 is the master; it polls the others, they answer with their status.", wait=True)
        r.say("The address is not compiled in: it is a configuration word at the end of flash, <b>0x3FF8</b>, "
              "which production programming writes per node, and embeddyn writes per emulated node.", wait=True)
        self.code_card("main.c: start-up", section(src, "int main(void)", None))
        r.say("At start-up the firmware reads that word: the node id in the low byte, the node count above it. "
              "Receive is interrupt-driven with the FIFO on; between frames the node sleeps in WFI.", wait=True)
        self.code_card("main.c: the master", section(src, "static void master(void)", "int main(void)"))
        r.say("The master polls node 2 to 124 in turn, waits 4 milliseconds for each answer with one retry, then "
              "broadcasts a summary of the round.", wait=True)
        self.terminal("bash: ~/embeddyn-tutorial/uartnet-demo")
        r.say("Build it with <b>./build.sh release</b>.")
        out = self.sh("./build.sh release 2>&1 | tail -n 8") if not r.dry else "[100%] Built target lp_mspm0c1104.elf"
        r.term_type("./build.sh release", prompt=PROMPT)
        r.term_out(out, lines_per_frame=2)
        r.pad_to_voice()

    def ch3_network(self):
        r = self.r
        r.chapter("3 · The network file")
        spec = (EXAMPLE / "uartnet.yaml").read_text()
        if not r.dry:
            (PROJ / "uartnet.yaml").write_text(spec)
        body = "\n".join(l for l in spec.splitlines() if not l.startswith("#"))
        self.code_card("uartnet.yaml", body)
        r.say("<b>uartnet.yaml</b> describes the network: the board, 124 nodes, the one firmware, the build command, "
              "the UART on the line, and where each node's configuration word goes.", wait=True)
        r.say("The quantum is how often Renode synchronises the nodes. Keep it at or below one character time, "
              "87 microseconds at 115200 baud, or frames garble; embeddyn warns when it is longer.", wait=True)
        self.terminal("bash: ~/embeddyn-tutorial/uartnet-demo")
        r.say("<b>uartnet script</b> writes the Renode script: one machine per node, all UARTs connected to one hub, "
              "the ELF loaded and the node's word written.")
        out = self.sh(f"{UARTNET} script uartnet.yaml") if not r.dry else ".uartnet/line.resc"
        r.term_type(f"{SHOWN} script uartnet.yaml", prompt=PROMPT)
        r.term_out(out.strip().replace(str(PROJ) + "/", ""))
        cmd = "grep -c 'mach create' .uartnet/line.resc; sed -n '/node002/,/mach clear/p' .uartnet/line.resc | head -n 9"
        out = self.sh(cmd) if not r.dry else "124"
        r.term_type(cmd, prompt=PROMPT)
        r.term_out(out.replace(str(HOME), "~"), lines_per_frame=2)
        r.pad_to_voice()
        r.hold(2.0)

    def ch4_run(self):
        r = self.r
        r.chapter("4 · Run and monitor 124 nodes")
        self.terminal("bash: ~/embeddyn-tutorial/uartnet-demo")
        r.say("<b>uartnet run</b> starts all 124 nodes in one Renode and follows the line: a status line every "
              "second, with frames, nodes heard, bad frames, firmware versions and the master's summary.")
        r.term_type(f"{SHOWN} run uartnet.yaml --log .uartnet/frames.jsonl", prompt=PROMPT)
        if r.dry:
            r.pad_to_voice()
            return
        self.net_start()
        r.pad_to_voice()
        r.say("Loading 124 boards takes about 20 seconds; what follows is a time-lapse.", "Time-lapse: Renode loads "
              "124 nodes (about 20 s), then a poll round of 123 slaves takes about 25 s of real time")
        self.follow(lambda l: "SUMMARY" in l, timeout=240, hold=0.25)
        r.pad_to_voice()
        r.say("After the first round, the master's summary: 123 nodes answered, none missing, firmware version 1, "
              "no bad frame on the line.", wait=True)
        self.shot("ch4_run")
        r.say("In a second terminal, <b>uartnet monitor --all</b> decodes every frame on the line: who sent it, to "
              "whom, and what it says.")
        mon = self.sh(f"timeout 6 {UARTNET} monitor uartnet.yaml --all | head -n 14", timeout=60)
        self.terminal("bash: monitor")
        r.term_type(f"{SHOWN} monitor uartnet.yaml --all", prompt=PROMPT)
        r.term_out(mon, lines_per_frame=2)
        r.pad_to_voice()
        r.hold(2.0)

    def ch5_deploy(self):
        r = self.r
        r.chapter("5 · Change the code, deploy to every node")
        src = (PROJ / "main.c").read_text() if not r.dry else (EXAMPLE / "main.c").read_text()
        new = src.replace("#define FW_VERSION    1u", "#define FW_VERSION    2u")
        self.code_card("main.c (edited)", "\n".join(l for l in new.splitlines()[22:27]),
                       note="- #define FW_VERSION    1u\n+ #define FW_VERSION    2u")
        r.say("Now develop: change the code, here the firmware version from 1 to 2, while the network keeps running.",
              wait=True)
        if not r.dry:
            (PROJ / "main.c").write_text(new)
        self.terminal("bash: ~/embeddyn-tutorial/uartnet-demo")
        r.say("<b>uartnet deploy</b> builds, loads the new ELF into every node of the running network, writes the "
              "addresses again and restarts all 124 nodes at the same virtual instant.")
        r.term_type(f"{SHOWN} deploy uartnet.yaml", prompt=PROMPT)
        if r.dry:
            r.pad_to_voice()
            return
        out = self.sh(f"{UARTNET} deploy uartnet.yaml 2>&1 | grep -v -E '^-- |^\\[ *[0-9]+%\\] (Building|Linking)' | tail -n 6",
                      timeout=300)
        r.term_out(out)
        r.pad_to_voice()
        r.say("Back in the run's terminal, the line restarts, and after one round every node reports version 2.",
              "Time-lapse: the run's status lines after the deploy")
        self.terminal("bash: uartnet run")
        self.net_lines()                                   # skip what came before the deploy
        self.follow(lambda l: "firmware v2 " in l and "SUMMARY" in l and "v2" in l.split("|")[-1], timeout=300,
                    hold=0.25, every=4)
        r.pad_to_voice()
        self.shot("ch5_deployed")
        r.say("One build, one command, 124 nodes running it.", wait=True)
        self.net_stop()

    def ch6_vscode(self):
        r = self.r
        r.chapter("6 · In VS Code")
        tasks = (EXAMPLE / ".vscode" / "tasks.json").read_text()
        if not r.dry:
            (PROJ / ".vscode").mkdir(exist_ok=True)
            shutil.copy(EXAMPLE / ".vscode" / "tasks.json", PROJ / ".vscode" / "tasks.json")
        labels = re.findall(r'"label": "([^"]+)"', tasks)
        self.code_card(".vscode/tasks.json", "\n".join(f'{{"label": "{l}", ...}}' for l in labels)
                       + '\n\n"network: deploy": "group": {"kind": "build", "isDefault": true}',
                       note="tasks: run, deploy (the default build task), monitor, stop")
        r.say("The project's VS Code tasks wrap the same commands. <b>network: deploy</b> is the default build "
              "task: edit, press Control Shift B, and every node runs the new code.", wait=True)

    def ch7_lab(self):
        r = self.r
        r.chapter("7 · The network in the Lab")
        lab = (EXAMPLE / "lab.yaml").read_text().replace("name: mspm0c1104-uartnet", "name: uartnet-demo")
        if not r.dry:
            (PROJ / "lab.yaml").write_text(lab)
        self.code_card("lab.yaml", section(lab, "step_seconds", "signals:"))
        r.say("In the Lab, one Renode instance with the option <b>network: uartnet.yaml</b> is the whole network. "
              "Bindings with a machine name reach single nodes, here LED 1 of the first and the last node.", wait=True)
        r.terminal(False)
        self.ws("design")
        r.say("Open the project's <b>lab.yaml</b>.")
        r.click_el("#btn-open", settle=0.4)
        self.field("#open-path", str(PROJ / "lab.yaml"))
        r.click_el("#btn-open-path", settle=2.0)
        r.wait_for("return document.querySelector('#schematic .sch-node') !== null", 30)
        r.pad_to_voice()
        r.say("Run it for 0.3 seconds of virtual time: Renode loads the 124 nodes, then the Lab steps them in "
              "50 millisecond steps.")
        self.set_inspector("duration", "0.3")
        r.click_el('#dock-tabs [data-dock="analyzer"]', settle=0.5)
        self.dock_height(470)
        self.caption_top(True)
        r.click_el("#btn-run", settle=0.5)
        r.pad_to_voice()
        if r.dry:
            return
        r.caption("Time-lapse: 124 nodes for 0.3 s of virtual time take about 90 s")
        r.wait_for("return /running/i.test(document.getElementById('sim-status').textContent)", 120)
        self.timelapse("return !/running/i.test(document.getElementById('sim-status').textContent)",
                       seconds_per_frame=0.4, every=3.0, timeout=900)
        r.caption("")
        self.shot("ch7_run")
        r.say("The <b>Analyzer</b> lists every frame on the line: time, UART, sender and addressee by node name, "
              "and the decoded command: POLL, STATUS, SUMMARY.")
        r.hold_live(1.0)
        r.pad_to_voice()
        r.say("Filter by type: <b>type==SUMMARY</b> keeps the master's summaries.")
        self.field("#an-filter", "type==SUMMARY", enter=True)
        r.hold_live(0.6)
        r.pad_to_voice()
        if r.js("return document.querySelectorAll('#an-rows .an-row').length") or r.dry:
            r.click_el("#an-rows .an-row", settle=0.8)
            r.say("Select one: the field tree and the bytes, with the CRC checked. Bad frames are flagged red.")
            r.highlight(r.rect("#an-tree"))
            r.pad_to_voice()
            r.highlight(None)
        self.shot("ch7_analyzer")
        r.say("<b>src==node042</b> follows a single node; the pcap button exports the line for Wireshark.")
        self.field("#an-filter", "src==node042", enter=True)
        r.hold_live(0.6)
        r.pad_to_voice()
        r.highlight(r.rect("#an-pcap-uart"))
        r.hold(1.5)
        r.highlight(None)
        self.field("#an-filter", "", enter=True)
        self.caption_top(False)

    def ch8_end(self):
        r = self.r
        r.chapter("")
        r.card("""<h1>What you built</h1><ul>
          <li><span class=k>uartnet-demo/</span>: pinout, DriverLib CMake project, env.sh, build.sh</li>
          <li><span class=k>main.c</span>: one firmware; the node address from the word at 0x3FF8</li>
          <li><span class=k>uartnet.yaml</span>: 124 LP-MSPM0C1104 nodes on one UART line</li>
          <li><span class=k>run / monitor / deploy / stop</span>, and the same as VS Code tasks</li>
          <li><span class=k>lab.yaml</span>: the network in the Lab, frames in the Analyzer</li></ul>
          <h2>Guide: docs/guides/uart-network.md · example: examples/mechatronics/firmware/mspm0c1104-uartnet</h2>""")
        r.say("That is the whole network: one pinout, one firmware, one file that makes 124 nodes of it, a monitor "
              "of the line, and one command that deploys your next build to every node.", wait=True)
        r.hold(1.5)


def short(line, width=132):
    """A status line for the terminal card: the summary on its own line when the line is long."""
    line = re.sub(r"\s+", " ", line)
    if len(line) > width and " | " in line:
        head, tail = line.split(" | ", 1)
        return f"{head}\n    | {tail}"
    return line


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--lab", default="http://127.0.0.1:8792/")
    ap.add_argument("--until", default="ch8_end")
    ap.add_argument("--from", dest="start", default="ch0_title", help="skip the chapters before (their files must exist)")
    a = ap.parse_args()
    r = Recorder(a.out, dry=a.dry)
    t = NetTutorial(r, a.lab)
    names = ["ch0_title", "ch1_pins", "ch2_firmware", "ch3_network", "ch4_run", "ch5_deploy", "ch6_vscode", "ch7_lab",
             "ch8_end"]
    if a.start != "ch0_title":
        r.open(t.lab)
    try:
        for name in names[names.index(a.start):]:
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
        t.net_stop()
        r.save_timeline()
        print("video length %.1f s, %d frames, %d clips" % (r.t, len(r.frames), len(r.clips)))


if __name__ == "__main__":
    main()
