"""TTGO LoRa32 boards and the NEO-6M: the example's own C++ on this computer, the parts, and the two boards in Renode."""
import json
import os
import re
import shutil
import subprocess

import pytest
import yaml

from embeddyn.mechatronics import devboards
from embeddyn.mechatronics.devboards import EXAMPLES, renode_root

FOLDER = EXAMPLES / "projects/lora-gps-tracker"

PROGRAM = r"""
#include "nmea.h"
#include "report.h"
#include <cassert>
#include <cstdio>
static bool give(Nmea &n, const char *s) {
    uint8_t sum = 0; for (const char *p = s; *p; p++) sum ^= (uint8_t)*p;
    char line[128]; snprintf(line, sizeof line, "$%s*%02X\r\n", s, sum);
    bool done = false; for (const char *p = line; *p; p++) done |= n.feed(*p);
    return done;
}
int main() {
    Nmea n;
    assert(!give(n, "GPGGA,103005.00,4729.87400,N,01902.41200,E,1,08,0.90,110.4,M,40.5,M,,"));
    assert(give(n, "GPRMC,103005.00,A,4729.87400,N,01902.41200,E,10.000,90.00,271126,,,A"));
    assert(n.fix.valid && n.fix.latitude == 474979000 && n.fix.longitude == 190402000);
    assert(n.fix.satellites == 8 && n.fix.altitude == 110 && n.fix.speed == 185 && n.fix.second == 5);
    assert(give(n, "GPRMC,103006.00,A,3351.65000,S,15112.50000,W,0.000,,271126,,,A"));        /* the other half of the world */
    assert(n.fix.latitude == -338608333 && n.fix.longitude == -1512083333);
    assert(give(n, "GPRMC,103007.00,V,,,,,,,271126,,,N") && !n.fix.valid && n.fix.latitude == -338608333);
    for (const char *p = "$GPRMC,103008.00,A,4729.87400,N,01902.41200,E,10.000,90.00,271126,,,A*00\r\n"; *p; p++) assert(!n.feed(*p));
    for (int i = 0; i < 500; i++) n.feed('x');                                               /* noise does not overrun the buffer */
    for (const char *p = "\r\n$*\r\n$,*2C\r\n$GPRMC*4B\r\n"; *p; p++) n.feed(*p);
    assert(n.fix.broken >= 2 && !n.fix.valid);

    Report a, b; uint8_t bytes[Report::SIZE];
    a.id = 7; a.number = 65535; a.valid = true; a.latitude = -338608333; a.longitude = -1512083333; a.altitude = -12; a.speed = 185; a.satellites = 9;
    a.write(bytes);
    assert(b.read(bytes, sizeof bytes) && b.id == 7 && b.number == 65535 && b.valid && b.latitude == a.latitude && b.longitude == a.longitude);
    assert(b.altitude == -12 && b.speed == 185 && b.satellites == 9 && !b.read(bytes, 17));
    bytes[0] = 0; assert(!b.read(bytes, 18));
    float m, d;
    wayTo(474979000, 190402000, 475005951, 190402000, &m, &d); assert(fabsf(m - 300) < 1 && d < 0.1f);
    wayTo(474979000, 190402000, 474979000, 190348800, &m, &d); assert(fabsf(m - 400) < 2 && fabsf(d - 270) < 0.1f);
}
"""


def test_the_programs_read_the_gps_and_pack_the_report(tmp_path):
    compiler = shutil.which("g++") or shutil.which("c++")
    if not compiler:
        pytest.skip("needs a C++ compiler")
    (tmp_path / "test.cpp").write_text(PROGRAM)
    subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-g", "-fsanitize=address,undefined", "-I", str(FOLDER / "firmware/common"),
                    str(tmp_path / "test.cpp"), "-o", str(tmp_path / "test")], check=True)
    done = subprocess.run([str(tmp_path / "test")], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr


def test_the_boards_and_the_module_are_in_the_library():
    from embeddyn.mechatronics.arduino_parts import BY_ID as parts
    from embeddyn.mechatronics.boardkit.kinds import KINDS

    for key in ("v21", "v2", "v1"):
        assert devboards.board(f"ttgo_lora32_{key}").firmware.is_file()
        assert parts[f"ttgo-lora32-{key}"]["lab_board"] == f"ttgo_lora32_{key}"
    assert "NEO-6M-0-001" in parts["neo-6m-gps"]["model"] and "pps" in [r.name for r in KINDS["gnss"].roles]


def _has_boards():
    renode = os.environ.get("RENODE_BIN")
    root = renode and renode_root(renode)
    return bool(root) and (root / "platforms/boards/lilygo/ttgo_lora32_v2_1.repl").is_file() and (root / "tools/esp32/bootrom/esp32_bootrom.elf").is_file()


lora32 = pytest.mark.skipif(not _has_boards(), reason="needs a Renode with the TTGO LoRa32 (RENODE_BIN)")


@lora32
@pytest.mark.parametrize("key", ["v21", "v2", "v1"])
def test_each_revision_finds_its_radio(key):
    result = devboards.check(devboards.board(f"ttgo_lora32_{key}"), seconds=1.6)
    assert result["ok"], result
    assert any("SX127x, version 0x12" in line for line in result["console"]), result


def _run(seconds, dragged=None, **initial):
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator

    raw = yaml.safe_load((FOLDER / "lora-gps-tracker.yaml").read_text(encoding="utf-8"))
    raw["duration_seconds"] = seconds
    for signal, value in initial.items():
        raw["signals"][f"{signal}.value"]["initial"] = value
    project = MechatronicProject.from_mapping(raw, FOLDER)
    text = {}
    lab = CoSimulationOrchestrator(project, build_adapters(project, mock=False))
    for row in lab.iterate():
        if dragged and row["time"] >= 3:
            lab.adapters["boards"].uart_write("air.lines", f"place {dragged}\n")
            dragged = None
        for event in row.get("__events__", []):
            text.setdefault(event["topic"], []).append(str(event["payload"]).rstrip())
    return text, row


@lora32
def test_the_base_knows_where_the_tracker_is():
    text, last = _run(9.0, east=-1200.0, north=900.0)
    assert any("software 7.03" in line for line in text["tracker.console"])
    found = [m for line in text["base.console"] if (m := re.search(r"(\d+) m away at (\d+) deg; (-\d+) dBm, SNR (-?[\d.]+) dB; (\d+) came, 0 missed", line))]
    assert found, text["base.console"][-5:]
    metres, bearing, strength = (float(found[-1][i]) for i in (1, 2, 3))
    assert abs(metres - 1500) < 5 and abs(bearing - 307) <= 1
    assert abs(strength - (10 - 25.2 - 32 * 3.176)) < 7 and abs(last["air.strength"] - strength) <= 1      # 10 dBm, exponent 3.2, 1500 m
    pulses = [int(m[1]) for line in text["tracker.console"] if (m := re.search(r"(\d+) pulses, 0 broken", line))]
    assert pulses[-1] >= 3
    links = json.loads(text["air.lines"][-1])["links"]
    assert [link[:3] for link in links] == [[0, 1, 3]]                                     # tracker to base, LoRa


@lora32
def test_no_satellites_and_out_of_reach():
    text, _ = _run(5.0, satellites=0.0)
    assert any("no GPS fix, 0 satellites" in line for line in text["base.console"])
    text, _ = _run(5.0, east=30000.0)
    assert any("sent 1 in" in line for line in text["tracker.console"]) and not any("from tracker" in line for line in text["base.console"])


@lora32
def test_a_drag_on_the_map_stays_though_the_sliders_have_another_place():
    text, _ = _run(9.0, dragged="tracker 200 0")
    places = [m[1] for line in text["base.console"] if (m := re.search(r"(\d+ m away at \d+ deg)", line))]
    assert places[-1] == "200 m away at 90 deg", places
