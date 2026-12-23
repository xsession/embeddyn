"""Firmware variables by name (variables.py), and read and written while the firmware runs (watch.py, the Lab's routes)."""

import json
import os
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
from concurrent.futures import Future
from pathlib import Path

import pytest

from embeddyn.local.variables import variables
from embeddyn.local.watch import LinkError, OpenOcdLink, Watch, started_machines, tcl_port
from embeddyn.mechatronics.gui.studio import Studio, StudioError

HERE = Path(__file__).with_name("firmware")
ELF = HERE / "watched.elf"
RENODE = os.environ.get("RENODE_BIN") or shutil.which("renode")
OPENOCD = os.environ.get("OPENOCD_BIN") or shutil.which("openocd")


# -- names and types ------------------------------------------------------------------------------------------------
def test_types_and_places():
    symbols = variables(ELF)
    kinds = {name: (one.kind, one.size, one.type) for name, one in symbols.roots.items()}
    assert kinds["ticks"] == ("uint", 4, "uint32_t") and kinds["position"] == ("int", 4, "int32_t")
    assert kinds["speed"][0] == "float" and kinds["precise"][:2] == ("float", 8) and kinds["on"][0] == "bool"
    assert kinds["phase"] == ("enum", 1, "phase_t") and kinds["where"][0] == "pointer" and kinds["grid"][2] == "uint16_t[2][3]"
    assert kinds["count.calls"][0] == "uint" and "hidden" in kinds                # static ones, of a function and of a file
    assert not symbols.resolve("version").writable and symbols.resolve("ticks").writable
    base = symbols.roots["pid"].address
    assert [symbols.resolve(f"pid.{m}").address - base for m in ("kp", "ki", "limit[0]", "limit[2]", "bits.a")] == [0, 4, 8, 12, 14]
    assert symbols.resolve("grid[1][2]").address == symbols.roots["grid"].address + 10
    for wrong in ("nothing", "pid.x", "grid[2]", "grid[0][3]", "ticks.x", "pid..kp", ""):
        with pytest.raises(ValueError):
            symbols.resolve(wrong)


def test_the_debug_information_agrees_with_the_symbol_table():
    from elftools.elf.elffile import ELFFile
    with ELF.open("rb") as handle:
        table = {s.name: (s["st_value"], s["st_size"]) for s in ELFFile(handle).get_section_by_name(".symtab").iter_symbols() if s["st_info"]["type"] == "STT_OBJECT"}
    roots = variables(ELF).roots
    for name in ("ticks", "position", "speed", "precise", "phase", "on", "pid", "big", "grid", "where", "version", "steps"):
        assert (roots[name].address, roots[name].size) == table[name]


def test_values_become_bytes_and_back():
    one = variables(ELF).resolve
    for name, value in (("position", -7), ("big", -(2**60)), ("precise", 0.1), ("on", True), ("pid.limit[1]", -32768), ("where", 0x20000004)):
        assert one(name).decode(one(name).encode(value)) == value
    assert one("phase").encode("HOLD") == b"\x03" and one("phase").text(2) == "RAMP" and one("where").text(0x20) == "0x00000020"
    assert one("ticks").encode("0x10") == b"\x10\0\0\0" and one("ticks").encode("3.0") == b"\x03\0\0\0"
    low, high = one("pid.bits.a"), one("pid.bits.b")
    byte = high.encode(17, low.encode(5, b"\0"))
    assert (low.decode(byte), high.decode(byte)) == (5, 17) and byte == b"\x8d"
    for name, wrong in (("position", 2**31), ("ticks", -1), ("pid.bits.a", 8), ("on", 2), ("ticks", "1.5"), ("phase", "NOPE"), ("speed", "fast"), ("speed", 1e300)):
        with pytest.raises(ValueError):
            one(name).encode(wrong, b"\0")


def test_search():
    find = lambda q, **k: [row["name"] for row in variables(ELF).search(q, **k)["variables"]]  # noqa: E731
    assert find("pid.") == ["pid.kp", "pid.ki", "pid.limit", "pid.bits"] and find("pid.limit[") == [f"pid.limit[{i}]" for i in range(3)]
    assert find("POS") == ["position"] and find("kp") == ["pid.kp"] and find("pid.l") == ["pid.limit"]
    assert find("grid[1]") == ["grid[1]"] and find("pid.limit[2]") == ["pid.limit[2]"] and find("grid[7]") == []
    assert len(find("", limit=3)) == 3 and variables(ELF).search("", limit=3)["more"]


def test_without_debug_information_the_symbol_table_is_used(tmp_path):
    objcopy = shutil.which("arm-none-eabi-objcopy") or shutil.which("llvm-objcopy")
    if not objcopy:
        pytest.skip("no objcopy for ARM")
    subprocess.run([objcopy, "--strip-debug", ELF, tmp_path / "bare.elf"], check=True)
    symbols = variables(tmp_path / "bare.elf")
    assert not symbols.debug and symbols.resolve("ticks").size == 4 and "unknown" in symbols.resolve("ticks").type
    assert symbols.resolve("pid[1]").address == symbols.roots["pid"].address + 4


def test_files_without_variables_say_why(tmp_path):
    (tmp_path / "a.bin").write_bytes(b"\0" * 64)
    (tmp_path / "b.elf").write_bytes(b"\x7fELF" + b"\xff" * 60)
    for path, why in ((None, "ELF"), (tmp_path / "a.bin", "HEX and BIN"), (tmp_path / "b.elf", "cannot be read"),
                      (Path("examples/mechatronics/firmware/devboards/bin/launchxl_f28069m.elf"), "C2000")):
        with pytest.raises(ValueError, match=why):
            variables(path)


# -- reading and writing ----------------------------------------------------------------------------------------------
class Memory:
    """A chip whose memory is this ELF file's."""
    machine, machines = "chip", ["chip"]

    def __init__(self, symbols):
        self.bytes, self.symbols, self.running, self.broken, self.time = {}, symbols, True, False, 0.0
        for address, data in symbols.code:
            self.write(address, data)

    def read(self, places):
        if self.broken:
            raise LinkError("the cable is out")
        return [bytes(self.bytes.get(address + i, 0) for i in range(size)) for address, size in places]

    def write(self, address, data):
        self.bytes.update({address + i: byte for i, byte in enumerate(data)})

    def moment(self):
        self.time += 0.01
        return self.running, self.time

    def close(self):
        pass


def until(condition, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := condition():
            return found
        time.sleep(0.02)
    raise AssertionError("it did not happen")


@pytest.fixture
def watched():
    points, symbols = [], variables(ELF)

    def publish(new):
        points.extend(new)
        done = Future()
        done.set_result(len(new))
        return done
    chip = Memory(symbols)
    watch = Watch(chip, symbols, publish)
    yield watch, chip, points
    watch.close()


def test_a_watch_publishes_at_its_rate(watched):
    watch, chip, points = watched
    assert watch.same is True
    chip.write(watch.symbols.resolve("speed").address, struct.pack("<f", 2.5))
    watch.choose(["speed", "pid.bits.a", "on"], 100)
    until(lambda: len(points) > 150)
    status = watch.status()
    assert {p.channel for p in points} == {"speed", "pid.bits.a", "on"} and {p.kind for p in points if p.channel == "on"} == {"logic"}
    assert status["variables"][0]["value"] == 2.5 and 50 < status["real"] < 110 and status["gap"] >= 0.009 and status["speed"] > 0
    chip.write(watch.symbols.resolve("speed").address, struct.pack("<f", float("nan")))            # no number: no point, and no broken JSON
    until(lambda: watch.status()["variables"][0]["value"] is None)
    json.dumps(watch.status(), allow_nan=False)


def test_a_firmware_that_stands_still_adds_no_points(watched):
    watch, chip, points = watched
    chip.running = False
    watch.choose(["ticks"], 200)
    until(lambda: points)
    time.sleep(0.3)
    assert len(points) == 1 and not watch.status()["running"]
    assert watch.write("ticks", 9)["value"] == 9
    until(lambda: points[-1].value == 9)


def test_writing(watched):
    watch, chip, _ = watched
    assert watch.write("phase", "HOLD") == {"variable": "phase", "value": 3, "text": "HOLD"}
    chip.write(watch.symbols.resolve("pid.bits.a").address, b"\xff")
    watch.write("pid.bits.a", 0)
    assert chip.read([(watch.symbols.resolve("pid.bits.b").address, 1)]) == [b"\xf8"]              # its neighbour keeps its bits
    for name, value, why in (("version", 1, "constant"), ("pid", 1, "inside"), ("position", "x", "whole number")):
        with pytest.raises(ValueError, match=why):
            watch.write(name, value)


def test_limits_errors_and_another_build(watched):
    watch, chip, _ = watched
    for names, rate, why in ((["grid"], 10, "inside"), (["ticks"], 0, "rate"), (["ticks"] * 2 + [f"steps[{i}]" for i in range(4)] + ["on", "big", "speed", "phase", "where", "hidden"], 1000, "points a second")):
        with pytest.raises(ValueError, match=why):
            watch.choose(names, rate)
    chip.broken = True
    watch.choose(["ticks"], 50)
    assert "cable" in until(lambda: watch.status()["error"])
    other = Memory(watch.symbols)
    other.write(watch.symbols.code[0][0], b"\x55")
    second = Watch(other, watch.symbols, lambda points: Future())
    assert second.same is False
    second.close()


def test_the_last_points_are_stored_when_it_ends():
    stored, symbols = [], variables(ELF)

    def publish(new):
        done = Future()
        threading.Timer(0.3, lambda: (stored.extend(new), done.set_result(len(new)))).start()      # a slow store
        return done
    watch = Watch(Memory(symbols), symbols, publish)
    watch.choose(["ticks"], 100)
    time.sleep(0.5)
    taken = watch.status()["variables"][0]["value"]
    watch.close()
    assert taken == 0 and len(stored) > 30


# -- OpenOCD ------------------------------------------------------------------------------------------------------------
def test_ports_and_machines_from_the_logs():
    assert tcl_port(["Info : Listening on port 6666 for tcl connections", "Info : Listening on port 7777 for tcl connections"]) == 7777
    assert tcl_port(["Info : Listening on port 4444 for telnet connections"]) is None
    assert started_machines(["09:33:28.7059 [INFO] pump: Machine started.", "[INFO] fan: Machine started.", "[INFO] pump: Machine started."]) == ["pump", "fan"]


# a real OpenOCD without a chip: its own Tcl port and interpreter, the target's memory is a table of this script
CONFIG = """
adapter driver dummy
transport select jtag
jtag newtap chip cpu -irlen 4 -expected-id 0
target create chip.cpu testee -chain-position chip.cpu
gdb port disabled; telnet port disabled; tcl port %d
init
set mem [dict create]; set state running
rename chip.cpu chip.real
proc chip.cpu {what args} {
  global mem state
  if {$what eq "curstate"} { return $state }
  if {$what eq "stop"} { set state halted; return }
  if {$what ni {read_memory write_memory}} { return [chip.real $what {*}$args] }
  lassign $args address width rest
  if {$address >= 0x40000000} { error "failed to $what" }
  set n [expr {$width / 8}]
  if {$what eq "write_memory"} {
    foreach v $rest { for {set i 0} {$i < $n} {incr i} { dict set mem [expr {$address + $i}] [expr {($v >> 8 * $i) & 255}] }; incr address $n }
    return
  }
  set found {}
  for {set k 0} {$k < $rest} {incr k} {
    set v 0
    for {set i 0} {$i < $n} {incr i} { set at [expr {$address + $i}]; if {[dict exists $mem $at]} { set v [expr {$v | [dict get $mem $at] << 8 * $i}] } }
    lappend found [format 0x%%x $v]; incr address $n
  }
  return $found
}
echo "the chip is there"
"""


@pytest.fixture
def openocd(tmp_path):
    if not OPENOCD:
        pytest.skip("OpenOCD not installed")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    (tmp_path / "chip.cfg").write_text(CONFIG % port)
    log = (tmp_path / "log").open("w+")
    process = subprocess.Popen([OPENOCD, "-f", str(tmp_path / "chip.cfg")], stdout=log, stderr=subprocess.STDOUT)
    try:
        def ready():
            assert process.poll() is None, (tmp_path / "log").read_text()
            return "the chip is there" in (tmp_path / "log").read_text()
        until(ready)
        yield port
    finally:
        process.terminate()
        process.wait(10)
        log.close()


def test_openocd_reads_and_writes(openocd):
    link = OpenOcdLink(openocd)
    assert link.machine == "chip.cpu" and link.machines == ["chip.cpu"] and link.moment() == (True, None)
    data = bytes(range(1, 16))
    link.write(0x20000001, data)                                 # in bytes, words cannot do it
    link.write(0x20000020, struct.pack("<d", 0.1))
    link.write(0x20000030, b"\xfe\xff")
    assert link.read([(0x20000001, 15), (0x20000020, 8), (0x20000030, 2), (0x20000004, 4)]) == [data, struct.pack("<d", 0.1), b"\xfe\xff", data[3:7]]
    with pytest.raises(LinkError, match="failed to read_memory"):
        link.read([(0x40000000, 4)])
    assert link.read([(0x20000001, 1)]) == [b"\x01"]             # an error does not disturb the next answer
    link.command("chip.cpu stop")
    assert link.moment()[0] is False
    link.close()
    with pytest.raises(LinkError, match="no target"):
        OpenOcdLink(openocd, "other")


@pytest.fixture
def studio(tmp_path):
    studio = Studio(tmp_path / "data", tmp_path)
    yield studio
    studio.close()


def ask(studio, method, path, body=None, **query):
    return studio.handle(method, path, {k: [str(v)] for k, v in query.items()}, "application/json", json.dumps(body or {}).encode())


def put(studio, name):
    return studio.store.put_asset(HERE / name, name=name).id


def test_the_lab_attaches_to_a_running_openocd(studio, openocd):
    firmware = put(studio, "watched.elf")
    session = ask(studio, "POST", "sessions/attach", {"port": openocd, "firmware_asset_id": firmware})
    path = f"sessions/{session['id']}"
    status = ask(studio, "POST", f"{path}/watch", {"variables": ["position", "pid.kp"], "rate": 50})
    assert status["same_program"] is False                       # the table is empty: this is not the program
    assert ask(studio, "POST", f"{path}/watch/write", {"variable": "pid.kp", "value": 2.5})["value"] == 2.5
    until(lambda: ask(studio, "GET", f"{path}/telemetry/channels")["channels"][-1:] and ask(studio, "GET", f"{path}/telemetry/channels")["channels"][-1]["points"] > 20)
    assert ask(studio, "GET", f"{path}/watch")["real"] > 10
    assert ask(studio, "POST", f"{path}/stop")["stopped"] is True
    assert studio.store.get_session(session["id"])["status"] == "stopped" and not ask(studio, "GET", f"{path}/watch")["connected"]
    with pytest.raises(StudioError, match="not running"):
        ask(studio, "POST", f"{path}/watch", {"variables": ["position"]})


def test_the_page_has_everything_its_script_asks_for():
    static = Path("embeddyn/mechatronics/gui/static")
    page, script = (static / "index.html").read_text(encoding="utf-8"), (static / "watch.js").read_text(encoding="utf-8")
    used = set(re.findall(r"\$\('(\w+)'\)", script)) | {"watchFind", "watchRate"}
    assert len(used) > 10 and not [name for name in used if f'id="{name}"' not in page]


# -- Renode: the real firmware --------------------------------------------------------------------------------------------
@pytest.mark.skipif(not RENODE, reason="Renode not installed (RENODE_BIN)")
def test_a_running_emulation(studio):
    session = ask(studio, "POST", "sessions", {"target": "renode", "firmware_asset_id": put(studio, "watched.elf"), "platform_asset_id": put(studio, "watched.repl")})
    path = f"sessions/{session['id']}"
    assert ask(studio, "GET", f"{path}/variables", query="po")["variables"][0]["name"] == "position"
    until(lambda: any("Machine started" in row["message"] for row in studio.store.query_logs(session_id=session["id"])), 60)
    status = ask(studio, "POST", f"{path}/watch", {"variables": ["ticks", "speed", "phase", "count.calls", "big"], "rate": 100})
    values = {row["name"]: row for row in status["variables"]}
    assert status["same_program"] is True and status["machine"] == "machine-0" and not status["error"]
    assert values["phase"]["text"] == "RAMP" and values["big"]["value"] == -3 and values["ticks"]["value"] > 0
    time.sleep(1.5)
    status = ask(studio, "GET", f"{path}/watch")
    assert status["real"] > 30 and status["speed"] > 0
    measured = ask(studio, "GET", f"{path}/telemetry/measure", since=0, until=time.time(), channel="speed")["channels"]["speed"]
    assert measured["min"] == -2.5 and measured["max"] == 100.0    # the steps that the firmware walks through
    other = studio.store.put_asset(Path("examples/mechatronics/firmware/motor-speed-control.elf"), name="other.elf").id
    status = ask(studio, "POST", f"{path}/watch", {"variables": ["ticks", "position"], "rate": 50, "firmware_asset_id": other, "skip_missing": True})
    assert status["same_program"] is False and "position" in status["missing"]
    status = ask(studio, "POST", f"{path}/watch", {"variables": ["ticks", "position"], "rate": 50, "firmware_asset_id": None})
    assert status["same_program"] is True and status["variables"][1]["value"] > -5     # back to the session's own file
    assert ask(studio, "POST", f"{path}/watch/write", {"variable": "position", "value": 100000})["value"] >= 100000
    ask(studio, "POST", f"{path}/input", {"line": "pause"})
    until(lambda: not ask(studio, "GET", f"{path}/watch")["running"])
    first = ask(studio, "GET", f"{path}/watch")["variables"][0]["value"]
    time.sleep(0.3)
    assert ask(studio, "GET", f"{path}/watch")["variables"][0]["value"] == first
    ask(studio, "POST", f"{path}/stop")
    assert not ask(studio, "GET", f"{path}/watch")["connected"]
