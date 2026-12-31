"""The wireless bridge example: its radio link on this computer with a channel that loses packets, and what is round the boards."""
import importlib.util
import os
import shutil
import subprocess

import pytest
import yaml

from embeddyn.mechatronics.comms.serial import rtu
from embeddyn.mechatronics.devboards import EXAMPLES, renode_root

FOLDER = EXAMPLES / "projects/wireless-bridge"

PROGRAM = r"""
#include "link.h"
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <string>
#include <vector>
using Bytes = std::vector<uint8_t>;
struct End { Link link; std::deque<Bytes>* air; std::vector<Bytes> out; };
static int loss, damage;
static void send(void* c, const uint8_t* p, size_t n) {
  assert(n <= 250);
  Bytes b(p, p + n);
  if (rand() % 100 < damage) b[rand() % n] ^= 1 << rand() % 8;
  if (rand() % 100 >= loss) static_cast<End*>(c)->air->push_back(b);
}
static void deliver(void* c, const uint8_t* p, size_t n) { static_cast<End*>(c)->out.emplace_back(p, p + n); }
static uint8_t key[16], other[16] = {1};

int main() {
  for (int i = 0; i < 16; i++) key[i] = i;
  uint8_t text[15];
  for (int i = 0; i < 15; i++) text[i] = i;
  assert(sipHash(key, text, 15) == 0xa129ca6149be45e5ULL);          // the example in the SipHash paper
  const uint8_t ask[] = {1, 3, 0, 0, 0, 4, 0x44, 0x09};
  assert(isModbusFrame(ask, 8) && !isModbusFrame(ask, 7));

  int whole = 0, frames = 0;
  for (loss = 0; loss <= 40; loss += 10) {
    damage = loss / 4;
    std::deque<Bytes> toB, toA;
    static End a, b;
    a = End(); b = End(); a.air = &toB; b.air = &toA;
    a.link.begin(key, 1, 0x1000 + loss, send, deliver, &a);
    b.link.begin(key, 1, 0x2000 + loss, send, deliver, &b);
    std::vector<Bytes> sent;
    uint32_t now = 0xFFFFFF00u;                                     // over the end of the clock too
    for (int step = 0; step < 60000; step++, now++) {
      if (a.link.idle() && step % 50 == 0 && step < 59000) {
        Bytes f(1 + rand() % 700);
        for (auto& x : f) x = rand();
        assert(a.link.frame(f.data(), f.size(), now));
        sent.push_back(f);
      }
      a.link.poll(now); b.link.poll(now);
      if (!toB.empty()) { auto p = toB.front(); toB.pop_front(); b.link.receive(p.data(), p.size(), now); }
      if (!toA.empty()) { auto p = toA.front(); toA.pop_front(); a.link.receive(p.data(), p.size(), now); }
    }
    size_t at = 0;                                                  // each one once, whole and in order, or not at all
    for (auto& f : b.out) { while (at < sent.size() && sent[at] != f) at++; assert(at < sent.size()); at++; }
    const auto& c = a.link.counts();
    assert(c.sent + c.lost == sent.size() && b.out.size() >= c.sent);
    if (loss == 0) assert(b.out.size() == sent.size() && c.repeats == 0);
    if (loss == 20) assert(b.out.size() >= sent.size() * 98 / 100);
    assert(a.link.up(now) && b.link.up(now) && a.out.empty());
    printf("%d%%: %zu of %zu\n", loss, b.out.size(), sent.size());
  }
  loss = damage = 0;                                                // a board with another key is not listened to
  std::deque<Bytes> toB, toA;
  static End a, b;
  a = End(); b = End(); a.air = &toB; b.air = &toA;
  a.link.begin(other, 1, 5, send, deliver, &a);
  b.link.begin(key, 1, 6, send, deliver, &b);
  a.link.frame(ask, 8, 0);
  for (uint32_t now = 0; now < 200; now++) {
    a.link.poll(now);
    while (!toB.empty()) { auto p = toB.front(); toB.pop_front(); b.link.receive(p.data(), p.size(), now); }
  }
  assert(b.out.empty() && toA.empty() && !b.link.up(200) && b.link.counts().strangers >= 6 && a.link.counts().lost == 1);
  Link empty;
  static uint8_t big[2000];
  empty.begin(key, 1, 7, send, deliver, &a);
  assert(!empty.frame(big, 0, 0) && !empty.frame(big, kMaxFrame + 1, 0));
}
"""


@pytest.mark.skipif(not shutil.which("g++"), reason="needs g++")
def test_the_link_gives_every_frame_once_and_in_order(tmp_path):
    (tmp_path / "test.cpp").write_text(PROGRAM)
    subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-O1", "-g", "-fsanitize=address,undefined", "-I", str(FOLDER / "firmware/wireless_bridge"),
                    str(tmp_path / "test.cpp"), "-o", str(tmp_path / "test")], check=True)
    done = subprocess.run([str(tmp_path / "test")], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr


@pytest.fixture
def bus():
    spec = importlib.util.spec_from_file_location("bridge_bus", FOLDER / "parts/bus.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_drive_answers_a_request_that_comes_in_pieces(bus):
    drive, ask = bus.Drive(), rtu(1, bytes([3, 0, 0, 0, 2]))
    for k, part in enumerate((ask[:3], ask[3:])):
        drive.receive(0.001 * k, "rx", {"proto": "uart", "data": part.hex(), "src": "field_end"})
        drive.advance(0.001 * k, 0.001 * (k + 1), {"temperature": 42.0})
    assert not drive.pop_events()
    drive.advance(0.004, 0.006, {"temperature": 42.0})
    [(_, port, answer)] = drive.pop_events()
    assert port == "tx" and answer["proto"] == "uart" and bytes.fromhex(answer["data"])[:5] == bytes([1, 3, 4, 420 >> 8, 420 & 255])


@pytest.mark.skipif(not os.environ.get("RENODE_BIN") or not (renode_root(os.environ["RENODE_BIN"]) / "tools/esp32/bootrom/esp32_bootrom.elf").is_file(),
                    reason="needs a Renode with the ESP32's boot ROM (RENODE_BIN)")
def test_modbus_goes_over_esp_now_between_two_emulated_boards():
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator

    raw = yaml.safe_load((FOLDER / "wireless-bridge.yaml").read_text(encoding="utf-8"))
    raw["duration_seconds"] = 3.0
    raw["signals"]["loss.value"]["initial"] = 20.0
    project = MechatronicProject.from_mapping(raw, FOLDER)
    last = CoSimulationOrchestrator(project, build_adapters(project, mock=False)).run()[-1]
    assert last["pc_end.link"] and last["field_end.link"] 
    assert last["computer.good"] >= 5 and last["computer.crc_errors"] == 0
    assert last["computer.temperature"] == 42 and last["drive.setpoint"] == 30
