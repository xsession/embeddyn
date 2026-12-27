"""Real hardware in a run (hil/real.py, names.py, wires.py, sketch.py, probe.py, found.py), against boards made of a pseudo terminal, a socket,
a CAN bus in memory and an OpenOCD that is none. Nothing that is plugged into this computer is opened."""
from __future__ import annotations

import os
import shutil
import socket
import struct
import subprocess
import threading
import time

import pytest

from embeddyn.mechatronics.adapters.engine import EngineAdapter
from embeddyn.mechatronics.hil import found, names, sketch
from embeddyn.mechatronics.hil.real import RealBoard, RealCan, RealSerial
from embeddyn.mechatronics.hil.wires import WireError

pty = pytest.importorskip("pty")


class Board:
    """The other end of a serial cable: a motor whose speed follows the duty."""

    def __init__(self, says=lambda b: f"speed={b.got.get('duty', 0) * 2} temp=21.5 pong=0") -> None:
        import tty
        self.end, far = pty.openpty()
        tty.setraw(self.end)
        tty.setraw(far)
        self.address, self._far = os.ttyname(far), far
        self.says, self.got, self.lines, self.mute = says, {}, [], False
        self.on = True
        os.set_blocking(self.end, False)
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        rest = b""
        while self.on:
            try:
                rest += os.read(self.end, 4096)
            except BlockingIOError:
                pass
            except OSError:
                return
            *whole, rest = rest.split(b"\n")
            for line in whole:
                self.lines.append(line.decode())
                numbers = names.heard(line.decode())
                if "ping" in numbers:
                    os.write(self.end, f"pong={int(numbers.pop('ping'))}\n".encode())
                self.got.update(numbers)
            if not self.mute:
                try:
                    os.write(self.end, (self.says(self) + "\n").encode())
                except (BlockingIOError, OSError):
                    pass
            time.sleep(0.005)

    def close(self) -> None:
        self.on = False
        self.thread.join(1)
        os.close(self.end)
        os.close(self._far)


@pytest.fixture
def board():
    one = Board()
    yield one
    one.close()


def run(part, seconds: float, values: dict, step: float = 0.01, start: float = 0.0):
    now, out = start, {}
    while now < start + seconds - 1e-9:
        out = part.step(now, now + step, values)
        now += step
    return out


def wait(until, seconds: float = 2.0) -> bool:
    latest = time.monotonic() + seconds
    while time.monotonic() < latest:
        if until():
            return True
        time.sleep(0.005)
    return False


# -- the lines that say what a board gives and takes --------------------------------------------------------------------------
def test_names_are_read_and_written_again():
    text = "speed [rpm] = tm.speed, a = buf[1,2]"
    assert ", ".join(names.written(r) for r in names.gives(text)) == text
    row, bare = names.takes("duty [%] 0..100 safe 5 slew 200 = pwm 9, angle -90..-10")
    assert (row.low, row.high, row.safe, row.slew, row.where) == (0, 100, 5, 200, "pwm 9")
    assert bare.safe == -10                              # the nearest to nothing
    assert names.written(row) == "duty [%] 0..100 safe 5 slew 200 = pwm 9"


@pytest.mark.parametrize("text, says", [("duty 0..100 safe 200", "outside"), ("duty safe 3", "range"), ("duty 5..1", "lower to the higher"), ("9x 0..1", "letter"),
                                        ("a 0..1, a 0..2", "twice"), ("a 0..1 slew -2", "slew"), ("a 0..1 quickly", "not understood")])
def test_what_is_wrong_with_a_name_is_said(text, says):
    with pytest.raises(names.NamesError, match=says):
        names.takes(text)


def test_the_usual_ways_to_print_numbers_are_understood():
    assert names.heard("speed:12.5,temp:-3e1") == {"speed": 12.5, "temp": -30.0}
    assert names.heard("Embeddyn:speed=1.5") == {"speed": 1.5}
    assert names.heard("a=1 b=nan c=0x12 d=2x") == {"a": 1.0}


# -- a board on a serial port -------------------------------------------------------------------------------------------------
def test_a_board_is_read_and_gets_only_safe_values_until_it_is_armed(board):
    part = RealBoard(board.address, gives="speed [rpm], temp [degC]", takes="duty [%] 0..100 safe 3")
    part.start({"duty": 80})
    try:
        out = run(part, 0.2, {"duty": 80})
        assert board.got["duty"] == 3 and out["speed"] == 6 and out["temp"] == 21.5 and out["link"] == 1
        part.arm()
        run(part, 0.2, {"duty": 80}, start=0.2)
        assert board.got["duty"] == 80
        run(part, 0.1, {"duty": 900}, start=0.4)
        assert board.got["duty"] == 100                  # held in its range
        assert wait(lambda: part.trip_ms is not None) and 0 < part.trip_ms < 500
        assert part.state()["state"] == "armed"
    finally:
        part.stop()
    assert wait(lambda: board.got["duty"] == 3)          # the end of the run


def test_a_run_with_hardware_keeps_to_the_clock(board):
    part = RealBoard(board.address, gives="speed")
    part.start({})
    try:
        began = time.monotonic()
        run(part, 0.5, {})
        assert 0.45 < time.monotonic() - began < 0.8
        assert part.rate == pytest.approx(1, abs=0.15)
    finally:
        part.stop()


def test_the_change_of_a_value_is_limited(board):
    part = RealBoard(board.address, gives="speed", takes="duty 0..100 safe 0 slew 50", arm="at once")
    part.start({})
    try:
        run(part, 0.4, {"duty": 100})
        assert 12 < part.sending["duty"] < 40            # 50 a second
    finally:
        part.stop()


def test_a_halted_run_leaves_the_hardware_safe_and_stays_so(board):
    part = RealBoard(board.address, gives="speed", takes="duty 0..100 safe 0", arm="at once")
    part.start({})
    try:
        run(part, 0.1, {"duty": 60})
        assert wait(lambda: board.got["duty"] == 60)
        assert wait(lambda: board.got["duty"] == 0)      # nobody steps
        assert "halted" in part.state()["why"]
        run(part, 0.1, {"duty": 60}, start=0.1)
        assert board.got["duty"] == 0                    # it does not begin to move again by itself
        part.arm()
        run(part, 0.1, {"duty": 60}, start=0.2)
        assert wait(lambda: board.got["duty"] == 60)
    finally:
        part.stop()


def test_a_run_that_is_too_slow_lets_go(board):
    part = RealBoard(board.address, gives="speed", takes="duty 0..100 safe 0", arm="at once", late=0.05)
    part.start({})
    try:
        part.step(0, 0.001, {"duty": 60})
        time.sleep(0.2)                                  # a millisecond that takes 200
        part.step(0.001, 0.002, {"duty": 60})
        assert not part.armed and "behind the clock" in part.state()["why"]
    finally:
        part.stop()


def test_the_emergency_stop_of_the_hardware_counts():
    board = Board(lambda b: f"speed=1 stop={int(b.got.get('duty', 0) > 50)}")
    part = RealBoard(board.address, gives="speed", takes="duty 0..100 safe 0", arm="at once")
    try:
        part.start({})
        run(part, 0.3, {"duty": 60})
        assert not part.armed and "emergency stop" in part.state()["why"]
        assert wait(lambda: board.got["duty"] == 0)
    finally:
        part.stop()
        board.close()


@pytest.mark.parametrize("when", ["stop", "hold"])
def test_hardware_that_falls_silent(board, when):
    part = RealBoard(board.address, gives="speed", takes="duty 0..100 safe 0", arm="at once", silent=0.1, when_lost=when)
    part.start({})
    try:
        run(part, 0.1, {"duty": 10})
        board.mute = True
        if when == "stop":
            with pytest.raises(WireError, match="nothing for"):
                run(part, 0.5, {"duty": 10}, start=0.1)
        else:
            out = run(part, 0.4, {"duty": 10}, start=0.1)
            assert out["link"] == 0 and out["speed"] == 20
        assert not part.armed
    finally:
        part.stop()


def test_a_board_that_says_something_else_is_told(board):
    part = RealBoard(board.address, gives="speed, current", silent=0.2)
    try:
        with pytest.raises(WireError, match="has not given current.*It says"):
            part.start({})
    finally:
        part.stop()


def test_without_a_range_nothing_begins(board):
    part = RealBoard(board.address, takes="duty")
    with pytest.raises(names.NamesError, match="range duty"):
        part.start({})
    part.stop()
    assert not board.lines


def test_no_port_and_a_strange_address():
    for address, says in (("", "where"), ("tcp://here", "write it as"), ("usb:NOSUCHDEVICE", "serial number"), ("/dev/nosuchport", "nosuchport")):
        with pytest.raises(WireError, match=says):
            RealBoard(address).start({})


def test_a_board_over_the_network():
    server = socket.create_server(("127.0.0.1", 0))
    got = []

    def serve() -> None:
        link, _ = server.accept()
        link.settimeout(0.01)
        with link:
            for _ in range(400):
                try:
                    link.sendall(b"speed=7\n")
                    got.append(link.recv(4096))
                except TimeoutError:
                    pass
                except OSError:
                    return
    threading.Thread(target=serve, daemon=True).start()
    part = RealBoard(f"tcp://127.0.0.1:{server.getsockname()[1]}", gives="speed", takes="duty 0..1 safe 0", arm="at once")
    try:
        part.start({})
        assert run(part, 0.1, {"duty": 0.5})["speed"] == 7
        assert wait(lambda: b"duty=0.5" in b"".join(got))
    finally:
        part.stop()
        server.close()


def test_in_a_project_its_pins_follow_its_settings(board):
    settings = {"address": board.address, "gives": "speed [rpm]", "takes": "duty [%] 0..100 safe 0"}
    assert RealBoard.port_names(settings) == (("duty",), ("speed", "link")) and RealBoard.port_units(settings) == {"speed": "rpm", "duty": "%"}
    one = EngineAdapter("embeddyn.mechatronics.hil.real:RealBoard", parameters=settings, inputs={"duty": "u"}, outputs={"speed": "motor.speed"})
    one.start({"u": 1.0})
    assert one.step(0.01, 0.01, {"u": 1.0}).outputs == {"motor.speed": 0.0}
    one.stop()


# -- buses --------------------------------------------------------------------------------------------------------------------
def test_a_real_serial_line_talks_with_the_emulated_one():
    board = Board(lambda b: "hello")
    part = RealSerial(board.address)
    try:
        part.start({})
        part.receive(0, "rx", {"proto": "uart", "data": b"duty=1\n".hex(), "src": "mcu"})
        assert wait(lambda: part.counts["received"] > 0)
        part.step(0, 0.01, {})
        (t, port, frame), *_ = part.pop_events()
        assert (t, port) == (0.01, "tx") and b"hello" in bytes.fromhex(frame["data"])
        assert not board.lines and part.counts["held back"] == 1
        part.arm()
        part.receive(0, "rx", frame)                     # its own bytes do not go round
        part.receive(0, "rx", {"proto": "uart", "data": b"duty=1\n".hex(), "src": "mcu"})
        part.receive(0, "rx", "a line of a console")
        assert wait(lambda: board.lines == ["duty=1", "a line of a console"])
    finally:
        part.stop()
        board.close()


def test_a_real_can_bus():
    can = pytest.importorskip("can")
    other = can.Bus(interface="virtual", channel="embeddyn-test")
    part = RealCan("virtual", "embeddyn-test", arm="at once")
    try:
        part.start({})
        other.send(can.Message(arbitration_id=0x181, data=b"\x01\x02", is_extended_id=False))
        assert wait(lambda: part.counts["received"] == 1)
        part.step(0, 0.01, {})
        frame = part.pop_events()[0][2]
        assert (frame["id"], frame["data"], frame["proto"]) == (0x181, "0102", "can") and "ext" not in frame
        part.receive(0, "rx", {"proto": "can", "id": 0x18FF0001, "data": "aa", "src": "ecu", "ext": True})
        got = other.recv(1)
        assert (got.arbitration_id, bytes(got.data), got.is_extended_id) == (0x18FF0001, b"\xaa", True)
        part.receive(0, "rx", {"proto": "can", "id": 0x5000, "data": "zz", "src": "ecu"})        # no frame: not sent, and no end of the run
        assert part.counts["sent"] == 1
    finally:
        part.stop()
        other.shutdown()


# -- a chip on a debug probe --------------------------------------------------------------------------------------------------
class NoOpenOcd:
    """Answers on a Tcl port as OpenOCD does, with some memory."""

    def __init__(self) -> None:
        self.memory, self.writes = bytearray(64), []
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        import re
        link, _ = self.server.accept()
        rest = b""
        while piece := link.recv(65536):
            rest += piece
            while b"\x1a" in rest:
                one, _, rest = rest.partition(b"\x1a")
                text = one.decode()
                if "target names" in text or "target current" in text:
                    answer = "chip.cpu"
                elif "write_memory" in text:
                    _, address, width, value = re.search(r"(write_memory) (0x\w+) (\d+) \{(0x\w+)\}", text).groups()
                    at = int(address, 16) - 0x20000000
                    self.memory[at:at + int(width) // 8] = int(value, 16).to_bytes(int(width) // 8, "little")
                    self.writes.append(address)
                    answer = ""
                else:
                    answer = " ".join(hex(int.from_bytes(self.memory[int(a, 16) - 0x20000000:][:int(w) // 8], "little")) for a, w, _ in re.findall(r"read_memory (0x\w+) (\d+) (\d+)", text))
                link.sendall(f"0 {{{answer}}}\x1a".encode())


def test_the_variables_of_a_real_chip():
    from embeddyn.mechatronics.hil.probe import RealChip
    chip = NoOpenOcd()
    chip.memory[0:4] = struct.pack("<f", 12.5)
    chip.memory[4:6] = struct.pack("<h", -7)
    part = RealChip(tcl_port=chip.port, gives="speed = 0x20000000:f32, count = 0x20000004:i16", takes="duty 0..1 safe 0.25 = 0x20000008:f32")
    try:
        part.start({"duty": 0.5})
        out = run(part, 0.1, {"duty": 0.5})
        assert out == {"speed": 12.5, "count": -7.0, "link": 1.0} and not chip.writes           # not armed: nothing is written
        part.arm()
        run(part, 0.1, {"duty": 0.5}, start=0.1)
        assert struct.unpack("<f", chip.memory[8:12])[0] == 0.5
    finally:
        part.stop()
    assert struct.unpack("<f", chip.memory[8:12])[0] == 0.25
    with pytest.raises(WireError, match="ELF"):
        RealChip(tcl_port=chip.port, gives="speed").start({})


# -- the firmware for the board ------------------------------------------------------------------------------------------------
STUB = """
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <chrono>
#include <thread>
#include <unistd.h>
#include <fcntl.h>
#include <termios.h>
enum { INPUT, OUTPUT, INPUT_PULLUP, LOW = 0, HIGH = 1 };
const int A0 = 100, A1 = 101;
int port, pwm = 0, angle = 0;
unsigned long millis() { using namespace std::chrono; return duration_cast<milliseconds>(steady_clock::now().time_since_epoch()).count(); }
void pinMode(int, int) {}
int analogRead(int p) { return p == A0 ? 200 : pwm; }
int digitalRead(int) { return angle > 90; }
void analogWrite(int, int v) { pwm = v; }
void digitalWrite(int, int) {}
struct Servo { void attach(int) {} void write(int v) { angle = v; } };
struct Port {
  int c = -1;
  void begin(long) {}
  bool available() { unsigned char b; if (c < 0 && ::read(port, &b, 1) == 1) c = b; return c >= 0; }
  int read() { int r = c; c = -1; return r; }
  void out(const std::string &s) { if (::write(port, s.data(), s.size()) < 0) {} }
  void print(const char *s) { out(s); } void print(char v) { out(std::string(1, v)); } void print(int v) { out(std::to_string(v)); }
  void print(float v, int n) { char b[40]; snprintf(b, sizeof b, "%.*f", n, v); out(b); }
  void println(const char *s) { out(std::string(s) + "\\r\\n"); } void println(long v) { out(std::to_string(v) + "\\r\\n"); }
} Serial;
"""


@pytest.mark.skipif(not shutil.which("g++"), reason="no compiler")
def test_the_sketch_is_a_working_other_end(tmp_path):
    import tty
    gives, takes = "volts [V] = A0 * 0.0049 - 0.5, seen = A1, up = D7", "duty [%] 0..100 safe 20 = pwm 9, angle [deg] 0..180 safe 90 = servo 10"
    text = sketch.sketch(gives, takes)
    (tmp_path / "board.cpp").write_text(STUB + text.replace("#include <Servo.h>", "") + """
int main(int, char **a) { port = open(a[1], O_RDWR | O_NOCTTY | O_NONBLOCK); setup(); for (;;) { loop(); std::this_thread::sleep_for(std::chrono::microseconds(200)); } }
""")
    subprocess.run(["g++", "-Wall", "-Werror=narrowing", "-o", tmp_path / "board", tmp_path / "board.cpp"], check=True)
    # two terminals back to back: the board's and the computer's
    (near, near_port), (far, far_port) = pty.openpty(), pty.openpty()
    for end in (near, near_port, far, far_port):
        tty.setraw(end)
    going = True

    def pump() -> None:
        import select
        while going:
            for end in select.select([near, far], [], [], 0.05)[0]:
                os.write(far if end == near else near, os.read(end, 4096))
    thread = threading.Thread(target=pump, daemon=True)
    thread.start()
    board = subprocess.Popen([tmp_path / "board", os.ttyname(far_port)])
    part = RealBoard(os.ttyname(near_port), gives=gives, takes=takes, arm="at once")
    try:
        part.start({})
        out = run(part, 0.4, {"duty": 60, "angle": 120})
        assert out["volts"] == pytest.approx(0.48, abs=1e-3) and out["seen"] == 153 and out["up"] == 1
        assert part.trip_ms is not None
        part._ends.set()                                 # the computer dies: nothing says safe
        part._guard.join(1)
        time.sleep(0.8)
        with part._lock:
            part._listen()
        assert part.values["seen"] == 51 and part.values["up"] == 0          # the board did so itself
    finally:
        part.stop()
        board.kill()
        board.wait()
        going = False
        thread.join(1)
        for end in (near, near_port, far, far_port):
            os.close(end)


@pytest.mark.parametrize("gives, takes, says", [("a", "", "its pin"), ("a = A0", "b 0..1 = pwm 9, c 0..1 = D9", "pin 9 is used twice"), ("", "", "first"), ("", "b = pwm 9", "range")])
def test_a_sketch_that_cannot_be_written(gives, takes, says):
    with pytest.raises(names.NamesError, match=says):
        sketch.sketch(gives, takes)


# -- what is plugged in --------------------------------------------------------------------------------------------------------
def test_can_adapters_are_found(tmp_path):
    for name, kind, flags in (("can7", "280", "0x40c1"), ("vcan1", "280", "0x80"), ("eth0", "1", "0x1003")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "type").write_text(kind)
        (tmp_path / name / "flags").write_text(flags)
    rows = found.can_adapters(tmp_path)
    assert [(r["address"], r["up"]) for r in rows] == [("can7", True), ("vcan1", False)] and "sudo ip link" in rows[1]["note"]


def test_listening_names_the_numbers(board):
    told = found.listen(board.address, seconds=0.2)
    assert told["numbers"] == {"speed": 0.0, "temp": 21.5} and told["readable"] and not board.lines
