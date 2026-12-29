"""The drone and its training ground (drones/): the physics against sums that can be done by hand, every ready track and lesson flown, the links and the page's API."""
from __future__ import annotations

import json
import math
import os
import shutil
import socket
import struct
import subprocess
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest

from embeddyn.mechatronics import drones
from embeddyn.mechatronics.drones import control, lessons, links, parts, plant, tracks, world
from embeddyn.mechatronics.drones.craft import STEP, Craft, angles
from embeddyn.mechatronics.drones.env import SEEN, DroneEnv
from embeddyn.mechatronics.drones.flight import Flight
from embeddyn.mechatronics.gui import drone as lab

ROOT = Path(__file__).parents[2]


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_DRONES_DIR", str(tmp_path / "drones"))


# -- the machine ----------------------------------------------------------------------------------------------------------------------
def test_it_falls_as_a_thing_with_drag_falls():
    c = Craft(parts.ready("trainer"), 1, noise=False)
    c.reset([0, 400, 0], 0)
    for _ in range(500):
        c.step([0, 0, 0, 0])
    assert c.v[1] == pytest.approx(-9.81 * 0.5, rel=0.03)                       # hardly any drag at 5 m/s
    for _ in range(9500):
        c.step([0, 0, 0, 0])
    assert 12 < -c.v[1] < math.sqrt(2 * c.p["mass"] * 9.81 / (1.225 * c.p["drag"][1])) * 1.05      # no faster than its body alone would let it


@pytest.mark.parametrize("key", parts.READY)
def test_the_thrust_at_the_hover_duty_carries_the_weight(key):
    build = parts.ready(key)
    about, c = parts.summary(build), Craft(build, 1, noise=False)
    assert 15 < about["hover"] < 60 and about["ratio"] > 1.8 and "warning" not in about
    c.reset([0, 50, 0], 0)
    for _ in range(1500):
        c.step([about["hover"] / 100] * 4)
    assert abs(c.accel[1] - 9.81) < 1.8                                         # worked out at 3.8 V a cell; a full pack has more


def test_motors_turn_it_the_way_the_mixer_expects():
    for more, axis, sign in (((0, 1, 2, 3)[0:0], 0, 0), ((2, 3), 0, 1), ((0, 2), 2, -1)):   # the left two: to the right; the rear two: nose down
        if not more:
            continue
        c = Craft(parts.ready("trainer"), 1, noise=False)
        c.reset([0, 20, 0], 0)
        for _ in range(60):
            c.step([0.35 if k in more else 0.2 for k in range(4)])
        assert c.w[axis] * sign > 0.5 and all(abs(c.w[k]) < 0.3 * abs(c.w[axis]) for k in range(3) if k != axis)


def test_rates_follow_the_formulas():
    actual = {**parts.RATES, "centre": [70] * 3, "most": [670] * 3, "expo": [0.0] * 3}
    assert control.rate(1, 0, actual) == pytest.approx(670) and control.rate(-1, 0, actual) == pytest.approx(-670)
    assert control.rate(0.01, 0, actual) == pytest.approx(0.70, abs=0.08)
    assert control.rate(1, 0, {**actual, "kind": "betaflight", "centre": [1] * 3, "most": [0.7] * 3}) == pytest.approx(200 / 0.3, rel=1e-6)
    for v in (30, 250, 600):
        assert control.rate(control.stick_for(v, 0, actual), 0, actual) == pytest.approx(v, rel=0.01)


@pytest.mark.parametrize("key", parts.READY)
def test_a_full_roll_stick_is_reached_fast_and_without_ringing(key):
    build = parts.ready(key)
    c, fc, hover = Craft(build, 1, noise=False), control.Controller(build), parts.summary(build)["hover"] / 100
    c.reset([0, 60, 0], 0)
    seen = []
    for n in range(700):
        c.step(fc.step([1.0 if n > 300 else 0, 0, 0, hover], "acro", True, c.gyro(), c.q, STEP))
        seen.append(math.degrees(c.w[0]))
    wanted = control.rate(1, 0, build["rates"])
    assert next(k for k, v in enumerate(seen[300:]) if v > 0.9 * wanted) < 60 and max(seen) < 1.12 * wanted and seen[-1] == pytest.approx(wanted, rel=0.06)


def test_builds_say_what_does_not_fit():
    with pytest.raises(parts.DroneError, match="does not fit the frame"):
        parts.checked({**parts.ready("whoop"), "prop": "127x3"})
    with pytest.raises(parts.DroneError, match="camera tilt"):
        parts.checked({**parts.ready("whoop"), "camera_tilt": "steep"})
    assert "warning" in parts.summary(parts.checked({**parts.ready("whoop"), "payload": 60}))


def test_the_battery_empties_and_the_endless_one_does_not():
    for endless in (False, True):
        c = Craft(parts.ready("whoop"), 1, endless=endless, noise=False)
        for _ in range(4000):
            c.step([1, 1, 1, 1])
        assert c.used > 30 and ((c.left == 1.0) if endless else (c.left < 0.98))


# -- tracks -----------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("key", [k for k in tracks.READY if tracks.ready(k)["gates"]])
def test_the_autopilot_flies_every_track(key):
    doc = tracks.ready(key)
    f = Flight(doc["drone"], doc, "race", laps=1, auto=0.5)
    touched = []
    while not f.over and not f.crash and f.clock < 90:
        f.advance(0.05, [0, 0, 0, 0])
        touched += [e for e in f.events if e["what"] in ("bump", "crash", "wrong") and f.clock > 1]
        f.events = []
    assert f.over and not touched and f.result["best"] == pytest.approx(f.result["time"])


def test_a_gate_counts_only_through_its_hole_and_the_right_way():
    w = world.World(world.checked({"gates": [{"at": [10, 0], "yaw": 0}]}))
    assert w.crossed(0, [9.9, 1, 0], [10.1, 1, 0]) == 1 and w.crossed(0, [10.1, 1, 0], [9.9, 1, 0]) == -1
    assert w.crossed(0, [9.9, 1, 1.5], [10.1, 1, 1.5]) == 0 and w.crossed(0, [9.9, 4, 0], [10.1, 4, 0]) == 0
    turned = world.World(world.checked({"gates": [{"at": [0, -10], "yaw": 90}]}))                       # 90 degrees to the left: towards -z
    assert turned.crossed(0, [0, 1, -9.9], [0, 1, -10.1]) == 1


def test_a_fast_hit_ends_the_flight_and_an_unbreakable_drone_goes_on():
    wall = {"things": [{"kind": "box", "at": [12, 0], "size": [1, 20, 40]}]}
    for tough in (False, True):
        f = Flight("trainer", wall, "free", unbreakable=tough)
        f.advance(0.05, [0, 0, 0, 0], "angle", True)
        for n in range(80):
            f.advance(0.05, [0, 0.6 if n > 10 else 0, 0, 0.26], "angle", True)
        assert bool(f.crash) is not tough and f.craft.x[0] < 12.5


def test_tracks_say_what_is_wrong():
    for doc, words in (({"place": "moon"}, "one of these places"), ({"gates": [{"kind": "ring", "at": [0, 0]}]}, "gate 1 is one of"), ({"gates": [{"at": [0, 0], "width": float("nan")}]}, "width"), ([], "by its gates")):
        with pytest.raises(parts.DroneError, match=words):
            world.checked(doc)
    with pytest.raises(parts.DroneError, match="needs a track with gates"):
        Flight("trainer", "field", "race")


def test_the_same_steps_give_the_same_flight():
    ways = []
    for parts_ in (1, 5):
        f = Flight("racer", "oval", "race", laps=1, auto=0.5)
        for _ in range(100 * parts_):
            f.advance(0.05 / parts_, [0, 0, 0, 0])
        ways.append(f.craft.x)
    assert ways[0] == ways[1]


# -- the school and tricks ---------------------------------------------------------------------------------------------------------------------
def fly(f, hand, wants, seconds, until):
    """The hand of plant.py on the sticks of a flight."""
    end = f.clock + seconds
    while f.clock < end and not until():
        roll, pitch, yaw = angles(f.craft.q)
        x, y, z = f.craft.x
        hand.integrate(f.clock, [], 0.01, {**wants, "x": x * 1000, "y": y * 1000, "z": z * 1000, "yaw": yaw})
        out = hand.output(0, [], {})
        f.advance(0.01, [out["roll"], out["pitch"], out["turn"], out["throttle"]], "angle", out["arm"] > 0.5)
    assert until()


@pytest.mark.parametrize("key", ["hover", "move"])
def test_a_careful_hand_passes_the_first_lessons(key):
    f, hand = Flight("trainer", kind="lesson", lesson=key), plant.Hand()
    for n, step in enumerate(f.lesson["steps"]):
        at = step.get("at", [0, 0])
        fly(f, hand, {"height": 2.0, "ahead": at[0], "side": at[1], "land": float(step["do"] == "land")}, 25, lambda: f.stage > n or f.over)
    assert f.over and f.result["stars"] == 3 and f.result["crashes"] == 0


def test_every_lesson_is_known_by_its_steps():
    for q in lessons.LESSONS:
        found = lessons.lesson(q["id"])
        assert found["steps"][0]["do"] == "arm" and found["track"]["id"] == f"lesson-{q['id']}"
        assert all(s["times"] >= 1 for s in found["steps"] if s["do"] in ("gates", "trick"))
    assert lessons.stars(10, 9, 0) == 3 and lessons.stars(10, 15, 1) == 1 and lessons.stars(10, 99, 5) == 1


def test_rolls_and_flips_are_seen_and_counted():
    f = Flight("trainer", "field", "freestyle", endless=True)
    f.advance(0.05, [0, 0, 0, 0], "acro", True)
    for _ in range(40):
        f.advance(0.05, [0, 0, 0, 0.6], "acro")
    said = []
    for sticks, seconds in (([1, 0, 0, 0.3], 0.56), ([0, 0, 0, 0.45], 0.5), ([0, -1, 0, 0.1], 0.56), ([0, 0, 0, 0.4], 0.5)):
        for _ in range(round(seconds / 0.01)):
            f.advance(0.01, sticks, "acro")
            said += [e["text"] for e in f.events if e["what"] == "trick"]
            f.events = []
    assert "Roll" in said and any(t.endswith(("Flip", "Power loop")) for t in said), said
    assert f.frame()["combo"] >= 200 and f.frame()["factor"] == 2


# -- links ----------------------------------------------------------------------------------------------------------------------------------------
def test_telemetry_has_the_layout_of_liftoff():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as heard:
        heard.bind(("127.0.0.1", 0))
        heard.settimeout(2)
        t = links.Telemetry({"EndPoint": f"127.0.0.1:{heard.getsockname()[1]}"})
        c = Craft(parts.ready("trainer"), 1, noise=False)
        c.reset([1, 2, 3], 0)
        c.rotors = [100.0, 200.0, 300.0, 400.0]
        t.send(c, [0.1, 0.2, 0.3, 0.4])
        data = heard.recv(1000)
        t.close()
    assert len(data) == 97 and data[80] == 4
    v = struct.unpack("<20f", data[:80])
    assert v[1:4] == pytest.approx((3, c.x[1], 1)) and v[7] == 1 and v[14:18] == pytest.approx((0.4, 0.3, 0.2, 0.1))       # x to the right, z forward; throttle, yaw, pitch, roll
    assert struct.unpack("<4f", data[81:]) == pytest.approx([w * 30 / math.pi for w in (400, 200, 300, 100)])      # left front, right front, left back, right back


def test_telemetry_stays_in_the_house():
    for to, words in (("8.8.8.8:9001", "own network"), ("example.com:9001", "address of numbers"), ("127.0.0.1", "a port")):
        with pytest.raises(parts.DroneError, match=words):
            links.Telemetry({"EndPoint": to})
    with pytest.raises(parts.DroneError, match="Weather"):
        links.Telemetry({"StreamFormat": ["Weather"]})


def test_a_stand_in_for_betaflight_flies_the_drone():
    """Speaks the packets of Betaflight's sitl.c with the Lab's own controller behind them; the real program was not at hand."""
    more, build, stop, told = 90, parts.ready("trainer"), threading.Event(), {}
    state, sticks = (socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2))
    state.bind(("127.0.0.1", links.Betaflight.STATE + more))
    sticks.bind(("127.0.0.1", links.Betaflight.STICKS + more))
    state.settimeout(0.2)
    sticks.setblocking(False)

    def firmware():
        fc, now = control.Controller(build), ([0.0, 0.0, 0.0, 0.0], False)
        while not stop.is_set():
            try:
                t, p, q, r, *_ = v = struct.unpack("<18d", state.recv(512))
            except TimeoutError:
                continue
            try:
                while True:
                    c = struct.unpack("<d16H", sticks.recv(512))[1:]
                    now = ([(c[0] - 1500) / 500, (c[1] - 1500) / 500, (c[3] - 1500) / 500, (c[2] - 1000) / 1000], c[4] > 1700)
                    told["aux2"] = c[5]
            except BlockingIOError:
                pass
            duty = fc.step(now[0], "angle", now[1], [math.degrees(p), -math.degrees(r), math.degrees(q)], [v[7], v[8], v[10], -v[9]], STEP)
            state.sendto(struct.pack("<HH16f", 4, 0, *(1000 + 1000 * d for d in duty), *[0.0] * 12), ("127.0.0.1", links.Betaflight.MOTORS + more))
    worker = threading.Thread(target=firmware, daemon=True)
    worker.start()
    link = links.Betaflight(9)
    try:
        f = Flight(build, "field", "free", link=link)
        hand = plant.Hand()
        fly(f, hand, {"height": 2.0, "ahead": 2.0, "side": -1.0}, 8, lambda: f.clock > 6)
        assert link.heard and told["aux2"] == 2000 and not f.crash
        assert math.dist(f.craft.x, [2, 2, -1]) < 0.7
    finally:
        stop.set()
        link.close()
        worker.join(2)
        state.close()
        sticks.close()


def test_the_radio_speaks_crsf():
    assert plant.crc8(b"123456789") == 0xBC                                      # the check value of CRC-8/DVB-S2
    frame = plant.crsf([0, 1, -1])
    assert len(frame) == 26 and frame[0] == 0xC8 and frame[1] == 24 and frame[2] == 0x16 and frame[-1] == plant.crc8(frame[2:-1])
    bits = int.from_bytes(frame[3:25], "little")
    assert [bits >> 11 * k & 0x7FF for k in range(3)] == pytest.approx([992, 1811, 173], abs=1)


# -- learning ------------------------------------------------------------------------------------------------------------------------------------------
def test_the_environment_begins_the_same_with_the_same_seed_and_rewards_the_way():
    env = DroneEnv("oval", "trainer")
    a, _ = env.reset(seed=7)
    first = [env.step([0, 0.1, 0, -0.4])[0] for _ in range(20)]
    b, _ = env.reset(seed=7)
    again = [env.step([0, 0.1, 0, -0.4])[0] for _ in range(20)]
    assert a.shape == (len(SEEN),) and (a == b).all() and (first[-1] == again[-1]).all()
    for _ in range(400):                                                         # motors nearly off: it comes down
        seen, reward, ended, cut, info = env.step([0, 0, 0, -1])
        if ended or cut:
            break
    assert env.flight.craft.touching or ended
    with pytest.raises(parts.DroneError, match="this track has none"):
        DroneEnv("field")


# -- the page's side --------------------------------------------------------------------------------------------------------------------------------------------
def test_a_race_from_the_page_is_kept_and_becomes_the_ghost(monkeypatch):
    begun = lab.do({"do": "start", "kind": "race", "track": "oval", "drone": "racer", "laps": 1, "options": {}})
    assert begun["counts"] and len(begun["track"]["bars"]) == len(begun["track"]["gates"]) == 8
    flight = lab._flights[begun["id"]]["flight"]
    from embeddyn.mechatronics.drones.pilot import Pilot
    pilot, sticks, frame = Pilot(flight.world, flight.build, 0.5, 1), [0, 0, 0, 0], begun["frame"]
    for _ in range(9000):
        if frame["t"] > 0:
            sticks = pilot.sticks(flight.craft, 0.005)
        frame = lab.do({"do": "frame", "id": begun["id"], "dt": 0.005, "sticks": sticks, "mode": "acro", "arm": True})
        if frame["over"]:
            break
    assert frame["over"] and frame["record"] is True
    json.dumps(frame)
    card = next(t for t in lab.do({"do": "list"})["tracks"] if t["id"] == "oval")
    assert card["best"] is None                                                  # one lap is another race than the track's three
    again = lab.do({"do": "start", "kind": "race", "track": "oval", "laps": 1, "options": {"rival": "best"}, "instead_of": begun["id"]})
    assert again["ghost"]["time"] == frame["result"]["time"] and begun["id"] not in lab._flights
    with pytest.raises(LookupError):
        lab.do({"do": "frame", "id": begun["id"], "dt": 0.01})
    lab.do({"do": "stop", "id": again["id"]})


def test_tracks_and_drones_are_kept_and_the_ready_ones_stay():
    made = lab.do({"do": "save", "track": {"name": "Garden", "gates": [{"at": [8, 0]}, {"at": [0, -8], "yaw": 180}]}})
    assert made["saved"]["id"] == "Garden" and any(t.get("own") for t in made["tracks"])
    assert lab.do({"do": "prove", "track": "Garden"})["best"] > 1
    bad = lab.do({"do": "prove", "track": {"gates": [{"at": [8, 0]}, {"at": [16, 0]}], "things": [{"kind": "box", "at": [12, 0], "size": [1, 30, 200]}]}})
    assert "problem" in bad
    with pytest.raises(parts.DroneError, match="comes with the Lab"):
        lab.do({"do": "save", "track": {"name": "oval"}})
    for name in ("../out", "a/b", ".hidden"):
        with pytest.raises(parts.DroneError):
            lab.do({"do": "save", "drone": {**parts.ready("racer"), "name": name}})
    (drones.folder() / "tracks" / "Torn.json").write_text("{", encoding="utf-8")
    assert next(t for t in lab.do({"do": "list"})["tracks"] if t["id"] == "Torn")["problem"]
    lab.do({"do": "remove", "track": "Garden"})
    with pytest.raises(parts.DroneError, match="stay"):
        lab.do({"do": "remove", "track": "oval"})


def test_the_command_and_the_assistants_tool():
    from typer.testing import CliRunner

    from embeddyn.mechatronics.cli import mechatronics_app
    said = CliRunner().invoke(mechatronics_app, ["drone"])
    assert said.exit_code == 0 and "oval" in said.output and "whoop" in said.output
    said = CliRunner().invoke(mechatronics_app, ["drone", "oval", "--laps", "1"])
    assert said.exit_code == 0 and "best lap" in said.output
    assert CliRunner().invoke(mechatronics_app, ["drone", "nowhere"]).exit_code == 2


# -- firmware ------------------------------------------------------------------------------------------------------------------------------------------------------
@pytest.mark.skipif(not os.environ.get("RENODE_BIN"), reason="needs Renode")
def test_firmware_on_an_emulated_f405_holds_the_drone():
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    project = replace(MechatronicProject.load(ROOT / "examples/mechatronics/drone/drone.yaml"), duration_seconds=4.0)
    rows = [{k: v[k] for k in ("time", "drone.x", "drone.y", "drone.z", "drone.roll", "drone.pitch", "fc.roll", "fc.pitch")} for v in CoSimulationOrchestrator(project, build_adapters(project)).iterate()]
    end = rows[-1]
    assert end["drone.y"] == pytest.approx(1500, abs=100) and abs(end["drone.x"]) < 400 and abs(end["drone.z"]) < 400
    assert max(abs(r["drone.roll"] - r["fc.roll"]) for r in rows[-500:]) < 2


@pytest.mark.skipif(not os.environ.get("RENODE_BIN"), reason="needs Renode")
def test_the_firmware_stops_the_motors_when_the_radio_falls_silent(monkeypatch):
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    project = replace(MechatronicProject.load(ROOT / "examples/mechatronics/drone/drone.yaml"), duration_seconds=2.6)
    adapters = build_adapters(project)
    advance = plant.Radio.advance
    monkeypatch.setattr(plant.Radio, "advance", lambda self, start, end, u: advance(self, start, end, {**u, "lost": float(start > 1.2)}))
    rows = [(v["time"], sum(v[f"fc.motor{k}"] for k in range(1, 5)), v["drone.y"]) for v in CoSimulationOrchestrator(project, adapters).iterate()]
    assert max(m for t, m, _ in rows if 0.9 < t < 1.2) > 0.6 and all(m == 0 for t, m, _ in rows if t > 1.9) and rows[-1][2] < 100


CONTROLS = """
import assert from 'node:assert';
const store={}; globalThis.localStorage={getItem:k=>store[k]??null,setItem:(k,v)=>{store[k]=v}};
let list=[]; Object.defineProperty(globalThis,'navigator',{value:{getGamepads:()=>list},configurable:true});
const { Hands, look, pad, layout, change } = await import('INPUT');
const btn=(n)=>Array.from({length:17},(_,k)=>({pressed:k===n}));
const f={armed:true,x:[0,2,0],q:[1,0,0,0],v:[0,0,0]};
// radio
list=[{id:'EdgeTX Radio',connected:true,mapping:'',index:0,axes:[0.5,-0.25,-1,0,1,1,0,0],buttons:btn(-1)}];
let h=new Hands(), r=h.read(.016,f,.3); assert.equal(r.arm,false,'switch on at the start must not arm');
list[0].axes[4]=-1; h.read(.016,f,.3); list[0].axes[4]=1; r=h.read(.016,f,.3); assert.equal(r.arm,true); assert.deepEqual(r.sticks,[.5,-.25,0,0]); assert.equal(r.mode,'angle');
list[0].axes[2]=1; list[0].axes[5]=-1; r=h.read(.016,f,.3); assert.equal(r.sticks[3],1); assert.equal(r.mode,'acro');
change(pad(),l=>{l.range={0:[-.5,.5]}}); assert.equal(look(pad()).s.roll,1);
// gamepad
list=[{id:'Pad',connected:true,mapping:'standard',index:0,axes:[0,0,0,0],buttons:btn(-1)}]; h=new Hands();
assert.equal(h.read(.016,{...f,armed:false},.3).sticks[3],0); list[0].buttons=btn(0); r=h.read(.016,{...f,armed:false},.3); assert.equal(r.arm,true); assert.equal(r.sticks[3],0,'a centred stick must not stop it from arming');
list[0].buttons=btn(-1); list[0].axes=[0,-.5,0,-1]; r=h.read(.016,f,.3); assert.ok(Math.abs(r.sticks[3]-.65)<1e-9); assert.equal(r.sticks[1],1); list[0].axes[1]=0; assert.ok(Math.abs(h.read(.016,f,.3).sticks[3]-.3)<1e-9);
console.log('controller logic ok');
"""


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_a_radio_and_a_gamepad_are_read_as_a_pilot_expects(tmp_path):
    (tmp_path / "droneinput.mjs").write_text((ROOT / "embeddyn/mechatronics/gui/static/droneinput.js").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "pad.mjs").write_text(CONTROLS.replace("INPUT", "./droneinput.mjs"), encoding="utf-8")
    out = subprocess.run([shutil.which("node"), str(tmp_path / "pad.mjs")], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
