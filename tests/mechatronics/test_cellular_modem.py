"""The SIM900 and BG96 models, spoken to in AT commands as a firmware does it (answers after the makers' manuals).

Opt-in: needs a Renode build with the models (``RENODE_BIN``), or their source in ``CELLULAR_SOURCE``.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from embeddyn.mechatronics.devboards import renode_root

RENODE = os.environ.get("RENODE_BIN")
SOURCE = os.environ.get("CELLULAR_SOURCE", "")
MODEL = "src/Infrastructure/src/Emulator/Peripherals/Peripherals/Parts/CellularModem.cs"
pytestmark = pytest.mark.skipif(not RENODE or not (SOURCE or (renode_root(RENODE) / MODEL).is_file()),
                                reason="needs a Renode build with the modem models (RENODE_BIN)")

# A port without a processor: the script types into it and reads what came.
PORT = """
using System; using System.Text;
using Antmicro.Renode.Core; using Antmicro.Renode.Peripherals; using Antmicro.Renode.Peripherals.Bus; using Antmicro.Renode.Peripherals.UART;
namespace Antmicro.Renode.Peripherals.Test {
    public class TypedPort : IUART, IDoubleWordPeripheral, IKnownSize {
        public TypedPort(uint baud) { BaudRate = baud; }
        public event Action<byte> CharReceived;
        public uint BaudRate { get; set; }
        public Bits StopBits => Bits.One; public Parity ParityBit => Parity.None; public long Size => 4;
        public void WriteChar(byte b) { heard.Append((char)b); }
        public void Say(string text) { foreach(var c in text + "\\r") CharReceived(this, c); }
        public void Give(string text) { foreach(var c in text) CharReceived(this, c); CharReceived(this, (char)26); }
        public void Exactly(string text) { foreach(var c in text) CharReceived(this, c); }
        public void Heard(string path) { System.IO.File.AppendAllText(path, heard.ToString().Replace("\\r", "<").Replace("\\n", ">") + "\\n"); heard.Clear(); }
        public void Reset() { } public uint ReadDoubleWord(long o) => 0; public void WriteDoubleWord(long o, uint v) { }
        private readonly StringBuilder heard = new StringBuilder();
    }
}
""".replace("CharReceived(this, c)", "CharReceived?.Invoke((byte)c)").replace("CharReceived(this, (char)26)", "CharReceived?.Invoke((byte)26)")


def talk(tmp_path, steps, extra=""):
    """Run `steps` (monitor lines; "@name" marks where to read a port) and give back what each reading heard."""
    (tmp_path / "TypedPort.cs").write_text(PORT)
    script = [f"include @{tmp_path}/TypedPort.cs"] + ([f"include @{SOURCE}"] if SOURCE else [])
    for name, model, baud in (("a", "SIM900", 9600), ("b", "BG96", 115200)):
        (tmp_path / f"{name}.repl").write_text(
            f"port: Test.TypedPort @ sysbus 0x1000\n    baud: {baud}\n\nmodem: Parts.{model} @ sysbus\n    uart: port\n{extra}")
        script += [f'mach create "{name}"', f"machine LoadPlatformDescription @{tmp_path}/{name}.repl", "mach clear"]
    marks = []
    for step in steps:
        who, _, what = step.partition(" ")
        if who == "run":
            script.append(f'emulation RunFor "{what}"')
            continue
        script.append(f'mach set "{who}"')
        if what == "?":
            marks.append(who)
            script.append(f"sysbus.port Heard '{tmp_path}/heard.txt'")
        elif what.startswith("."):
            script.append("sysbus.modem " + what[1:])
        else:
            verb, _, text = what.partition(" ") if what.startswith(("Give ", "Exactly ")) else ("Say", "", what)
            script.append(f"sysbus.port {verb} '{text}'")
    script.append("quit")
    (tmp_path / "talk.resc").write_text("\n".join(script) + "\n")
    done = subprocess.run([RENODE, "--console", "--disable-gui", "--plain", str(tmp_path / "talk.resc")], capture_output=True, text=True,
                          timeout=110, cwd=tmp_path)
    log = tmp_path / "heard.txt"
    heard = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    assert len(heard) == len(marks), done.stdout[-3000:] + done.stderr[-2000:]
    return heard


def test_sim900(tmp_path):
    ask = lambda text, wait="0.3": [f"a {text}", f"run {wait}", "a ?"]
    steps = ["run 6", "a ?", *ask("AT"), *ask("ATE0"), *ask("AT+CSQ;+CREG?"), *ask("AT+CMGF=1"),
             'a AT+CMGS="+15550199"', "run 0.2", "a ?", "a Give hello", "run 1.5", "a ?",
             *ask("AT+CIPSTATUS"), 'a AT+CSTT="internet"', "a AT+CIICR", "run 1.5", "a ?", *ask("AT+CIFSR"),
             *ask('AT+CIPSTART="TCP","example.com","7"', "0.6"), *ask("AT+CIPSEND=4"), "a Exactly ping", "run 0.6", "a ?",
             *ask("AT+CIPCLOSE"), *ask("AT+CIPSHUT", "0.6"),
             *ask("AT+SAPBR=1,1", "1.2"), "a AT+HTTPINIT", 'a AT+HTTPPARA="URL","http://example.com/"', "run 0.2", "a ?", *ask("AT+HTTPACTION=0", "0.8"),
             *ask("AT+HTTPREAD"), "a .Ring '+15550123'", "run 0.2", "a ?", *ask("ATA"), "a .SignalDbm -120", *ask("AT+CSQ;+CREG?"),
             *ask("AT+NONSENSE"), *ask("AT+CPOWD=1", "1"), *ask("AT")]
    got = iter(talk(tmp_path, steps))
    for wanted in ("Call Ready", "AT<<>OK<>", "OK", "<>+CSQ: 20,0<><>+CREG: 0,1<><>OK<>", "OK", "<>> ", "<>+CMGS: 1<><>OK<>", "<>STATE: IP INITIAL<>",
                   "<>OK<><>OK<>", "<>10.64.0.2<>", "<>OK<><>CONNECT OK<>", "<>> ", "<>SEND OK<>ping", "<>CLOSE OK<>", "<>SHUT OK<>",
                   "<>OK<>", "<>OK<><>OK<>", "<>OK<><>+HTTPACTION: 0,200,31<>", "<>+HTTPREAD: 31<>Hello from the emulated server><>OK<>",
                   "<>RING<>", "<>OK<>", "<>+CSQ: 99,99<><>+CREG: 0,0<><>OK<>", "<>ERROR<>", "<>NORMAL POWER DOWN<>"):
        line = next(got)
        assert wanted in line, (wanted, line)
    assert next(got) == ""


def test_bg96(tmp_path):
    ask = lambda text, wait="0.3": [f"b {text}", f"run {wait}", "b ?"]
    steps = ["run 5", "b ?", "b ATE0", "run 4", "b ?", *ask("AT+QGPSLOC=2"), *ask("AT+QGPS=1"), *ask("AT+QGPSLOC=2"), *ask("AT+CEREG?;+COPS?"),
             *ask('AT+QICSGP=1,1,"internet","","",1'), *ask("AT+QIACT=1", "1"), *ask("AT+QIACT?"),
             *ask('AT+QIOPEN=1,0,"TCP","example.com",80,0,0'), *ask("AT+QISEND=0"), "b Give ping", "run 0.4", "b ?", *ask("AT+QIRD=0,1500"), *ask("AT+QIRD=0,1500"),
             *ask('AT+QIOPEN=1,0,"TCP","example.com",80,0,0'), *ask("AT+QIGETERROR"), *ask("AT+QICLOSE=0"),
             *ask('AT+QMTOPEN=0,"broker.test",1883', "0.8"), *ask('AT+QMTCONN=0,"me"'), *ask('AT+QMTSUB=0,1,"cars/+/pos",0'),
             *ask('AT+QMTPUB=0,2,1,0,"cars/7/pos"'), "b Give here", "run 0.8", "b ?", "b .Publish 'cars/9/pos' 'there'", "run 0.1", "b ?",
             *ask("AT+QGPSLOC=2"), *ask("AT+QGPSLOC=0"), "b .Latitude -33.86081", *ask("AT+QGPSLOC=0"), "b .Satellites 0", *ask("AT+QGPSLOC=2"),
             "b .NetworkUp false", *ask("AT+QIACT?")]
    got = iter(talk(tmp_path, steps))
    for wanted in ("<>RDY<><>APP RDY<>", "OK", "<>+CME ERROR: 505<>", "<>OK<>", "<>+CME ERROR: 516<>", '<>+CEREG: 0,1<><>+COPS: 0,0,"embeddyn",8<><>OK<>',
                   "<>OK<>", "<>OK<>", '<>+QIACT: 1,1,1,"10.64.0.2"<><>OK<>', "<>OK<><>+QIOPEN: 0,0<>", "<>> ", '<>SEND OK<><>+QIURC: "recv",0<>',
                   "<>+QIRD: 4<>ping<><>OK<>", "<>+QIRD: 0<><>OK<>", "<>ERROR<>", "<>+QIGETERROR: 563,socket identity has been used<>", "<>OK<>",
                   "<>OK<><>+QMTOPEN: 0,0<>", "<>OK<><>+QMTCONN: 0,0,0<>", "<>OK<><>+QMTSUB: 0,1,0,0<>", "<>> ",
                   '<>OK<><>+QMTPUB: 0,2,0<><>+QMTRECV: 0,0,"cars/7/pos","here"<>', '<>+QMTRECV: 0,0,"cars/9/pos","there"<>',
                   ",47.49790,19.04020,0.9,110.0,3,000.00,0.0,0.0,271126,08<>", ",4729.8740N,01902.4120E,", ",3351.6486S,", "<>+CME ERROR: 516<>",
                   '<>+QIURC: "pdpdeact",1<><>+QMTSTAT: 0,1<><>OK<>'):
        line = next(got)
        assert wanted in line, (wanted, line)


def test_text_messages_and_the_power_key(tmp_path):
    steps = ["run 1", "a ?", "a .OnGPIO 0 false", "run 0.4", "a .OnGPIO 0 true", "run 4", "a AT", "run 0.2", "a ?",
             "a .OnGPIO 0 false", "run 1.1", "a .OnGPIO 0 true", "b .OnGPIO 0 false", "run 0.6", "b .OnGPIO 0 true", "run 9", "a ?",
             "a .Number '+15550111'", "a AT+CMGF=1", "b AT+CMGF=1", "run 0.2", "a ?", "b ?", 'b AT+CMGS="+15550111"', "run 0.2", "b Give come home", "run 2", "a ?",
             "a AT+CMGR=1", "run 0.2", "a ?", "a AT+CMGD=1,4", "a AT+CMGL=\"ALL\"", "run 0.3", "a ?"]
    got = talk(tmp_path, steps, "    powerKey: true\n")
    assert got[0] == "" and got[1] == ""                       # off, and a press that is too short
    assert "Call Ready" in got[2]
    assert '<>+CMTI: "SM",1<>' in got[5]
    assert re.search(r'\+CMGR: "REC UNREAD","\+15550100","","26/11/27,10:30:\d\d\+00"<>', got[6]) and "come home<><>OK<>" in got[6], got[6]
    assert "CMGL:" not in got[7] and got[7].count("OK") == 2


EXAMPLE = Path(__file__).resolve().parents[2] / "examples/mechatronics/projects/gsm-modems"
ESP32 = {"mcu": "ESP32", "platform": "cpus/espressif/esp32", "console": "uart0", "load": "spi1.flash LoadImage $bin 0",
         "setup": ["sysbus LoadELF @tools/esp32/bootrom/esp32_bootrom.elf"]}


def test_a_board_of_your_own_with_a_modem_and_a_gps(tmp_path):
    from embeddyn.mechatronics.boardkit import check, spec

    built = spec.build({"id": "tracker", "name": "Tracker", **ESP32, "parts": [
        {"id": "gsm", "kind": "modem", "model": "SIM900", "pins": {"bus": "uart1", "pwrkey": "GPIO4", "status": "GPIO5"}, "key": "high"},
        {"id": "lte", "kind": "modem", "pins": {"rx": "GPIO25", "tx": "GPIO26"}},
        {"id": "gps", "kind": "gnss", "model": "NEO-6M", "pins": {"bus": "uart2", "pps": "GPIO39"}},
        {"id": "relay", "kind": "led", "pin": "GPIO2"}]}, tmp_path)
    assert built.errors == []
    names = {knob.name for knob in built.board.knobs}
    assert {"gsm_signal", "lte_signal", "lte_lat", "lte_sats", "gps_alt", "gps_sats"} <= names
    result = check.run(built.board, EXAMPLE / "firmware/gsm_gate.bin", seconds=9)
    assert "gate: in the network, +CSQ: 20,0" in str(result), result


def test_the_car_opens_the_gate():
    import yaml

    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator

    raw = yaml.safe_load((EXAMPLE / "gsm-modems.yaml").read_text(encoding="utf-8"))
    raw["duration_seconds"] = 22.0
    raw["signals"]["car.button"]["initial"] = 1.0                 # held from the start: the program sees it once
    project = MechatronicProject.from_mapping(raw, EXAMPLE)
    text = {}
    for row in CoSimulationOrchestrator(project, build_adapters(project, mock=False)).run():
        for event in row.get("__events__", []):
            text.setdefault(event["topic"], []).append(str(event["payload"]).rstrip())
    car, gate = "\n".join(text["car.console"]), "\n".join(text["gate.console"])
    assert "car: text message to +15550101: OPEN (sent)" in car, car
    assert "gate: text message from +15550102: OPEN" in gate and "gate is open (sent)" in gate, gate
    assert "car: text message from +15550101: gate is open" in car, car
    assert 'car: published {"lat":47.49790,"lon":19.04020}' in car, car
    assert row["gate.open"] == 1
