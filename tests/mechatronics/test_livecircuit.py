"""A breadboard that runs (gui/livecircuit.py): what parts stand, the prepared netlist, and circuits in ngspice."""
import json
import math
import threading
import urllib.request
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import breadboard, livecircuit
from embeddyn.mechatronics.gui.livecircuit import LiveCircuit, fastest, heat, prepare, stress

CIRCUITS = Path(__file__).resolve().parents[2] / "examples/mechatronics/circuits"


def _library():
    try:
        from embeddyn.mechatronics.adapters.ngspice_shared import find_library
        return find_library()
    except Exception:                                    # noqa: BLE001
        return None


needs_ngspice = pytest.mark.skipif(_library() is None, reason="libngspice not found (set NGSPICE_LIBRARY)")


def _netlist(*cards: str) -> str:
    words = {word for card in cards for word in card.split()}
    models = [p["card"] for p in breadboard.PALETTE.values() if p.get("card") and p.get("model") in words]
    return "\n".join(["* test", *cards, *models, ".end"]) + "\n"


def _board(*cards: str):
    text = _netlist(*cards)
    return breadboard.auto_layout(breadboard.parse_netlist(text), name="test"), text


@pytest.fixture
def live():
    circuit = LiveCircuit()
    yield circuit
    circuit.stop()


def _run(circuit, seconds, changes=None, scope=None):
    answers = [circuit.run(0.02, changes, scope)]
    while answers[-1]["time"] - answers[0]["time"] + answers[0]["seconds"] < seconds:
        answers.append(circuit.run(0.02, None, scope))
    return answers


# -- without ngspice ------------------------------------------------------------------------------
def test_stress_knows_power_current_and_polarity():
    pins = {"1": {"v": 9, "i": 0.1, "p": 0.9}, "2": {"v": 0, "i": -0.1, "p": 0.0}}
    assert stress("resistor", "90", pins)[0] == pytest.approx(0.9 / 0.25)
    assert stress("resistor", "90 2W", pins)[0] == pytest.approx(0.45)
    assert stress("led", "", {"A": {"v": 2, "i": 0.06, "p": 0.12}, "K": {"v": 0, "i": -0.06, "p": 0}})[0] == pytest.approx(2)
    backwards = {"+": {"v": 0, "i": 0, "p": 0}, "-": {"v": 9, "i": 0, "p": 0}}
    assert stress("electrolytic", "10u", backwards)[0] == pytest.approx(6) and "wrong way" in stress("electrolytic", "10u", backwards)[1]
    assert stress("electrolytic", "10u 16V", {"+": {"v": 12, "i": 0, "p": 0}, "-": {"v": 0, "i": 0, "p": 0}})[0] == pytest.approx(12 / 16)


def test_heat_allows_the_rating_for_ever_and_destroys_faster_the_more_is_asked():
    def until_it_fails(load):
        warmth, time = 0.0, 0.0
        while warmth < 1 and time < 60:
            warmth, time = heat(warmth, load, 0.01), time + 0.01
        return time
    assert until_it_fails(1.0) >= 60 and until_it_fails(1.9) >= 60
    assert until_it_fails(30) < until_it_fails(4) < 5


def test_generators_go_on_where_they_were():
    for start in (0.0, 0.0003, 0.0107):
        card = livecircuit._delayed("V1 a 0 PULSE(0 5 1m 1u 1u 0.5m 1m)", start)
        delay = breadboard.parse_value(card.split("(")[1].split()[2])
        assert (1e-3 - delay) % 1e-3 == pytest.approx(start % 1e-3, abs=1e-12)
    assert fastest("V1 a 0 SIN(0 1 1k)") == pytest.approx(1e-3 / 60) and fastest("R1 a b 1k") == 5e-4


def test_every_pin_is_measured_and_a_failed_part_is_taken_out():
    board, text = _board("XB1 vcc 0 BAT_PP3", "R1 vcc a 470", "D1 a 0 LED_RED")
    circuit = prepare(board, text, {})
    assert circuit["probes"]["R1"]["pins"] == [["1", "vcc", "vz_r1_0"], ["2", "a", None]]
    assert "vz_r1_0 vcc z_r1_0 dc 0" in circuit["lines"] and any(line.startswith("R1 z_r1_0 a 470") for line in circuit["lines"])
    broken = prepare(board, text, {}, {"D1"})
    assert "* D1 has failed" in broken["lines"] and broken["probes"]["D1"]["pins"][0] == ["A", "a", None]


def test_footprints_of_the_packages():
    assert breadboard.footprint("timer555", 8) == [(0, "f"), (1, "f"), (2, "f"), (3, "f"), (3, "e"), (2, "e"), (1, "e"), (0, "e")]
    assert breadboard.footprint("button", 4) == [(0, "f"), (2, "f"), (2, "e"), (0, "e")]
    assert {row for _, row in breadboard.footprint("seg7", 10)} == {"h", "c"}
    assert breadboard.footprint("potentiometer", 3) == [(0, "e"), (1, "e"), (2, "e")]


# -- in ngspice -----------------------------------------------------------------------------------
@needs_ngspice
def test_an_led_lights_with_its_resistor_and_burns_without(live):
    live.start(*_board("XB1 vcc 0 BAT_PP3", "R1 vcc a 470", "D1 a 0 LED_RED"))
    last = _run(live, 2)[-1]
    current = last["parts"]["D1"]["A"]["i"]
    assert 0.013 < current < 0.016 and not last["failed"]
    assert last["parts"]["XB1"]["+"]["i"] == pytest.approx(-current, rel=1e-3)
    live.start(*_board("XB1 vcc 0 BAT_PP3", "D1 vcc 0 LED_RED"))
    last = _run(live, 1)[-1]
    assert "mA of 30 mA" in last["failed"]["D1"] and last["parts"]["D1"]["A"]["i"] == 0
    live.repair("D1")
    assert "D1" not in live.run(1e-4)["failed"] and live.run(0.05)["failed"]         # a new one goes the same way


@needs_ngspice
def test_the_555_blinks_at_the_frequency_of_its_data_sheet(live):
    live.start(*_board("XB1 vcc 0 BAT_PP3", "R1 vcc d 10k", "R2 d t 47k", "C1 t 0 1u", "XU1 0 t out vcc ct t d vcc NE555", "R3 out 0 10k"))
    times, volts = [], []
    for answer in _run(live, 1.5, scope=["out"]):
        times += answer["waves"]["out"][0]
        volts += answer["waves"]["out"][1]
    edges = [t for t, a, b in zip(times[1:], volts, volts[1:]) if a < 4 <= b]
    period = (edges[-1] - edges[1]) / (len(edges) - 2)
    assert period == pytest.approx(0.693 * (10e3 + 2 * 47e3) * 1e-6, rel=0.06)


@needs_ngspice
def test_a_change_while_it_runs_keeps_the_charge(live):
    board, text = _board("Vcc vcc 0 dc 5", "R1 vcc a 10k", "C1 a 0 100u", "XS1 a 0 0 a TACT_SWITCH on=0")
    live.start(board, text)
    charged = _run(live, 1)[-1]["nets"]["a"][0]
    assert charged == pytest.approx(5 * (1 - math.exp(-1)), abs=0.15)
    next(p for p in board["parts"] if p["id"] == "R1")["value"] = "100k"
    live.start(board, text, keep=True)
    after = _run(live, 0.04)[-1]
    assert after["nets"]["a"][0] == pytest.approx(charged, abs=0.1) and after["time"] > 1
    assert _run(live, 0.1, {"r.xs1.rs": 0.05})[-1]["nets"]["a"][0] < 0.05                   # the button is pressed


@needs_ngspice
def test_a_chip_takes_what_it_gives_from_its_supply(live):
    live.start(*_board("Vcc vcc 0 dc 5", "XU1 0 0 y 0 0 n1 0 n2 0 0 n3 0 0 vcc HC00", "R1 y 0 1k"))
    parts = _run(live, 0.1)[-1]["parts"]
    assert parts["R1"]["1"]["i"] == pytest.approx(5 / 1060, rel=0.02)
    assert -parts["Vcc"]["+"]["i"] == pytest.approx(parts["R1"]["1"]["i"], rel=0.02)
    assert abs(parts["XU1"]["GND"]["i"]) < 1e-4


@needs_ngspice
@pytest.mark.parametrize("key", sorted(breadboard.PALETTE))
def test_every_part_of_the_palette_runs(live, key):
    item = next(p for p in breadboard.palette() if p["id"] == key)
    nets = ["a", "0"] if len(item["pins"]) == 2 else [f"n{i}" for i in range(len(item["pins"]))]
    if "VCC" in item["pins"]:
        nets[item["pins"].index("VCC")], nets[item["pins"].index("GND")] = "a", "0"
    cards = ["Vin src 0 dc 3", "Rs src a 1k"] + ([f"Rn{i} {net} 0 10k" for i, net in enumerate(nets) if net.startswith("n")] + ["Rk n0 a 1k"] if len(nets) > 2 else [])
    live.start(*_board(*cards, " ".join(filter(None, [f"{item['letter']}9", *nets, item["model"], item["value"]])) if item["model"] or item["value"] else f"{item['letter']}9 {' '.join(nets)} 10u"))
    answer = _run(live, 0.05)[-1]
    assert answer["nets"] and f"{item['letter']}9" in answer["parts"]


@needs_ngspice
@pytest.mark.parametrize("name", ["blinker-555", "night-light", "nand-latch", "motor-speed"])
def test_the_example_boards_run(live, name):
    opened = breadboard.open_board(CIRCUITS / f"{name}.cir")
    assert opened["check"]["ok"]
    live.start(opened["board"], opened["netlist"])
    last = _run(live, 0.15)[-1]
    if name == "night-light":
        assert last["parts"]["D1"]["A"]["i"] < 1e-5
        last = _run(live, 0.1, {"r.xl1.rl": 1e5})[-1]                                         # it gets dark
        assert last["parts"]["D1"]["A"]["i"] > 5e-3
    if name == "nand-latch":
        assert last["parts"]["D2"]["A"]["i"] > 2e-3 > last["parts"]["D1"]["A"]["i"]
        _run(live, 0.05, {"r.xs1.rs": 0.05})
        last = _run(live, 0.05, {"r.xs1.rs": 1e9})[-1]
        assert last["parts"]["D1"]["A"]["i"] > 2e-3 > last["parts"]["D2"]["A"]["i"]           # it remembers
    if name == "motor-speed":
        assert last["inner"]["xm1.w"] > 20
    assert not last["failed"]


@needs_ngspice
def test_the_lab_runs_a_board(tmp_path):
    from embeddyn.mechatronics.gui.server import serve
    server = serve(port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def post(route, **body):
        request = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/api/{route}", data=json.dumps(body).encode(),
                                         method="POST", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read())
    try:
        made = post("breadboard/new", path=str(tmp_path / "mine.cir"))
        assert made["board"]["parts"] == [] and (tmp_path / "mine.cir").exists()
        board, text = _board("Vcc vcc 0 dc 5", "R1 vcc a 1k", "R2 a 0 1k")
        (tmp_path / "divider.cir").write_text(text, encoding="utf-8")
        started = post("breadboard/live", do="start", path=str(tmp_path / "divider.cir"), board=board)
        assert started["pins"]["R1"] == {"1": "vcc", "2": "a"}
        assert post("breadboard/live", do="run", seconds=0.01, scope=["a"])["nets"]["a"][0] == pytest.approx(2.5, abs=0.01)
        assert post("breadboard/live", do="stop")["ok"]
    finally:
        server.shutdown()
        server.server_close()
