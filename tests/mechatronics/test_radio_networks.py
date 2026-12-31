"""Radio networks of emulated ESP32, ESP8266 and nRF52840: the mesh by itself on this computer, and the example projects in Renode."""
import json
import os
import re
import shutil
import subprocess

import pytest
import yaml

from embeddyn.mechatronics.devboards import EXAMPLES, renode_root
from embeddyn.mechatronics.gui import server

FOLDER = EXAMPLES / "projects"

MESH = r"""
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include "mesh.h"
enum { N = 6 };                                   /* a row: each hears only the ones beside it */
static mesh nodes[N + 1];
static int off, loss, unmeasured;
static void run(uint32_t from, uint32_t to) {
    for (uint32_t t = from; t < to; t++) {
        for (int i = 1; i <= N; i++) {
            mesh_packet p;
            while (mesh_send(&nodes[i], t, &p)) {
                assert(p.length >= 10 && p.length <= MESH_SIZE);
                for (int k = i - 1; k <= i + 1; k += 2) {
                    if (k < 1 || k > N || i == off || k == off || rand() % 100 < loss) continue;
                    mesh_hear(&nodes[k], p.data, p.length, unmeasured && rand() % 4 == 0 ? -127 : -60 - k, t);
                }
            }
        }
    }
}
static const mesh_node *of(int at, int id) {
    for (int i = 0; i < MESH_NODES; i++) if (nodes[at].nodes[i].id == id) return &nodes[at].nodes[i];
    return 0;
}
int main(void) {
    for (int i = 1; i <= N; i++) { mesh_start(&nodes[i], i, MESH_ESP32, 0); nodes[i].value = 100 * i; }
    unmeasured = 1;
    run(0, 20000);
    const mesh_node *far = of(1, 6);
    assert(far && far->value == 600 && far->hops == 5 && far->via == 2 && far->received >= 18 && far->missed == 0);
    assert(of(1, 2)->strength == -61 && of(1, 3)->strength == 0);        /* a strength that nobody measured is not counted */
    loss = 20;
    run(20000, 60000);
    assert(of(1, 3)->received * 100 >= (of(1, 3)->received + of(1, 3)->missed) * 50);
    loss = 0; off = 4;                                                    /* the row is cut */
    run(60000, 70000);
    assert(70000 - of(1, 6)->at > MESH_FORGET_MS && 70000 - of(1, 3)->at < MESH_FORGET_MS);
    const uint8_t junk[12] = {MESH_MAGIC, 3, 9, 9, 1, 0, 1, 0, 0, 8};
    const uint32_t before = nodes[1].forwarded;
    mesh_hear(&nodes[1], junk, 12, -50, 70000);                           /* says 8 neighbours, has room for one */
    assert(!of(1, 9) && nodes[1].forwarded == before);
    mesh_report(&nodes[1], 70000, printf);
}
"""


def test_the_mesh_carries_readings_and_notices_a_cut(tmp_path):
    compiler = shutil.which("gcc") or shutil.which("cc")
    if not compiler:
        pytest.skip("needs a C compiler")
    (tmp_path / "test.c").write_text(MESH)
    subprocess.run([compiler, "-std=gnu11", "-Wall", "-Wextra", "-g", "-fsanitize=address,undefined", "-I", str(FOLDER / "mixed-mesh/firmware"),
                    str(tmp_path / "test.c"), "-o", str(tmp_path / "test")], check=True)
    done = subprocess.run([str(tmp_path / "test")], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert re.search(r"node 6 ESP32 6\.00 C, 5 hops over 2, \d+ of \d+ came, SILENT for \d+ s, hears 5 \(-66 dBm\)", done.stdout)
    node = shutil.which("node")
    if node:                                                              # the Lab's instrument reads the same lines
        source = (server.STATIC / "topology.js").read_text(encoding="utf-8")
        reader = source[source.index("export function readReport"):source.index("/** The newest and the one SPAN")].replace("export ", "")
        made = subprocess.run([node, "-e", reader + "console.log(JSON.stringify(readReport(JSON.parse(process.argv[1]))))", json.dumps(done.stdout.splitlines())],
                              capture_output=True, text=True, check=True)
        far = next(n for n in json.loads(made.stdout)["nodes"] if n["id"] == 6)
        assert (far["hops"], far["via"], far["hears"]) == (5, 2, [[5, -66]]) and far["silent"] > 6


def _run(name, seconds, **initial):
    """The last values, the lines of each console and the last report of the air."""
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator

    raw = yaml.safe_load((FOLDER / name / f"{name}.yaml").read_text(encoding="utf-8"))
    raw["duration_seconds"] = seconds
    for signal, value in initial.items():
        raw["signals"][signal.replace("__", ".")]["initial"] = value
    project = MechatronicProject.from_mapping(raw, FOLDER / name)
    rows = CoSimulationOrchestrator(project, build_adapters(project, mock=False)).run()
    text = {}
    for row in rows:
        for event in row.get("__events__", []):
            text.setdefault(event["topic"], []).append(str(event["payload"]).rstrip())
    air = json.loads(text.pop("air.lines")[-1])
    names = [n[0] for n in air["nodes"]]
    return rows[-1], text, {(names[a], names[b], kind): heard / sent for a, b, kind, heard, sent, *_ in air["links"] if sent}


def _has_roms():
    renode = os.environ.get("RENODE_BIN")
    return bool(renode) and all((renode_root(renode) / f"tools/{chip}/bootrom/{chip}_bootrom.elf").is_file() for chip in ("esp32", "esp8266"))


emulated = pytest.mark.skipif(not os.environ.get("RENODE_BIN"), reason="needs Renode (RENODE_BIN)")
espressif = pytest.mark.skipif(not _has_roms(), reason="needs a Renode with the boot ROMs of the ESP32 and ESP8266")


@emulated
@pytest.mark.parametrize("distance, least, most", [(10, 0.97, 1.0), (200, 0.2, 0.8)])
def test_bluetooth_reaches_only_so_far(distance, least, most):
    last, text, links = _run("ble-range-test", 8.0, distance__value=float(distance))
    assert least <= links["beacon", "receiver", 1] <= most
    assert any(line.startswith("range: ") and "dBm" in line for line in text["receiver.console"])
    assert abs(last["air.strength"] - (-64 if distance == 10 else -94)) <= 5


@espressif
def test_two_stations_join_the_network_and_one_reads_over_bluetooth():
    _, text, links = _run("wifi-ble-demo", 9.0)
    assert any("esp32 says" in line for line in text["hub.console"]) and any("esp8266 says" in line for line in text["hub.console"])
    assert any("over Bluetooth the hub says" in line for line in text["station.console"])
    assert any("joined, address 192.168.4." in line for line in text["esp8266.console"])
    assert links["station", "hub", 0] > 0.95 and links["station", "hub", 1] > 0.95


@espressif
def test_the_mesh_joins_boards_that_have_no_radio_in_common():
    _, text, links = _run("mixed-mesh", 8.0, temperature6__value=22.0)       # the reports come every five seconds
    assert not [k for k in links if k[2] == 0 and "nrf" in k[0] + k[1]] and not [k for k in links if k[2] == 1 and "8266" in k[0] + k[1]]
    seen = "\n".join(text["node3.console"])                               # an nRF52840 with the reading of an ESP8266
    assert re.search(r"node 6 ESP8266 2[12]\.\d\d C, \d hops over [14]", seen)
    assert re.search(r"node 3 nRF52840 .* 2 hops over [14]", "\n".join(text["node2.console"]))


@espressif
def test_an_esp32_starts_again_after_its_reset_button():
    board = FOLDER / "touch-menu"
    commands = [f"$bin=@{board / 'firmware/tbeam-menu-zephyr.bin'}", f"include @{board / 'boards/tbeam_touch/tbeam_touch.resc'}",
                "emulation SetGlobalAdvanceImmediately true", 'emulation RunFor "0.5"', "cpu0 PC", "sysbus WriteDoubleWord 0xF0A00000 1",
                'emulation RunFor "0.05"', "sysbus WriteDoubleWord 0xF0A00000 0", 'emulation RunFor "0.4"', "cpu0 PC", "quit"]
    done = subprocess.run([os.environ["RENODE_BIN"], "--console", "--disable-xwt", "--plain", "-e", "; ".join(commands)], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=240)
    before, after = [int(x, 16) for x in re.findall(r"^(0x[0-9A-Fa-f]+)\s*$", done.stdout, re.M)]
    assert before > 0x40080000 and after > 0x40080000                     # in the program, not at its start in the ROM
