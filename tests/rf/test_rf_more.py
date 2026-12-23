"""Cross-sections, envelope, Volterra, real parts, antennas, standards and fabrication files, against known answers."""
from __future__ import annotations

import base64
import io
import math
import tarfile
import xml.dom.minidom
from pathlib import Path

import numpy as np
import pytest
import yaml

from embeddyn.mechatronics.exact3d import kicad_pcb
from embeddyn.mechatronics.gui import rffield
from embeddyn.rf.design import antennas, envelope, library, lines, nonlinear, section, service
from embeddyn.rf.design.circuit import Circuit, DesignError

EXAMPLES = Path(service.__file__).parent / "examples"


def example(name):
    return yaml.safe_load((EXAMPLES / f"{name}.rf.yaml").read_text(encoding="utf-8"))


# -- cross-section -----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("w", [0.3e-3, 0.95e-3, 2.5e-3])
def test_a_microstrip_agrees_with_hammerstad(w):
    sub = lines.Substrate(er=4.4, h=0.5e-3, t=35e-6, tand=0.02)
    r = section.analyse([{"h": 0.5e-3, "er": 4.4, "tand": 0.02}], [{"x": 0, "w": w, "layer": 1, "t": 35e-6}], 1e9)
    line = lines.microstrip(w, sub, 1e8)
    assert r["z"] == pytest.approx(float(line.z0[0]), rel=0.015) and r["eeff"] == pytest.approx(float(line.eeff[0]), rel=0.015)
    assert r["loss_db_m"] == pytest.approx(float(lines.microstrip(w, sub, 1e9).alpha[0]) * lines.NEPER, rel=0.08) and r["accuracy"] < 0.02


def test_a_stripline_sees_one_plastic_and_no_far_end_crosstalk():
    layers = [{"h": 0.4825e-3, "er": 3.5, "tand": 0}, {"h": 0.5175e-3, "er": 3.5, "tand": 0}]
    one = section.analyse(layers, [{"x": 0, "w": 0.4e-3, "layer": 1, "t": 35e-6}], 1e9, cover=1e-6)
    assert one["z"] == pytest.approx(float(lines.stripline(0.4e-3, lines.Substrate(er=3.5, h=1e-3, t=35e-6), 1e9).z0[0]), rel=0.015) and one["eeff"] == pytest.approx(3.5, rel=0.01)
    two = section.analyse(layers, [{"x": 0, "w": 0.4e-3, "layer": 1, "t": 35e-6}, {"x": 0.6e-3, "w": 0.4e-3, "layer": 1, "t": 35e-6}], 1e9, cover=1e-6, length=0.1)
    air = section.analyse([{"h": 1e-3, "er": 3.5, "tand": 0}], [{"x": 0, "w": 0.4e-3, "layer": 1, "t": 35e-6}, {"x": 0.6e-3, "w": 0.4e-3, "layer": 1, "t": 35e-6}], 1e9, length=0.1)
    assert abs(two["fext_ps"]) < 0.05 * abs(air["fext_ps"]) and air["fext_ps"] < 0
    assert two["ze"] > one["z"] > two["zo"] and two["next"] > 0


def test_a_section_says_what_cannot_be():
    layer = [{"h": 1e-3, "er": 4, "tand": 0}]
    with pytest.raises(DesignError, match="touch"):
        section.analyse(layer, [{"x": 0, "w": 1e-3, "layer": 1, "t": 35e-6}, {"x": 0.5e-3, "w": 1e-3, "layer": 1, "t": 35e-6}], 1e9)
    with pytest.raises(DesignError, match="carry a signal"):
        section.analyse(layer, [{"x": 0, "w": 1e-3, "layer": 1, "t": 35e-6, "ground": True}], 1e9)
    r = service.tool("section", {"layers": [{"h": "0.2mm"}], "strips": [{"w": "0.3mm", "ground": True}, {"w": "0.3mm", "gap": "0.15mm"}, {"w": "0.3mm", "gap": "0.15mm", "ground": True}]})
    assert r["n"] == 1 and r["z"] < float(lines.microstrip(0.3e-3, lines.Substrate(er=4.3, h=0.2e-3), 1e8).z0[0])                     # ground beside the line


# -- envelope and Volterra ----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name, dbm", [("power_amplifier_1ghz", -10), ("power_amplifier_1ghz", 3)])
def test_the_envelope_of_two_tones_is_harmonic_balance(name, dbm):
    c = Circuit(example(name))
    f = float(c.sweep()[100])
    e, hb = envelope.envelope(c, f + 1e6, dbm, "two tones", 1e6)["two_tone"], nonlinear.two_tone(c, f, f + 2e6, dbm, 7)
    assert e["tone_dbm"] == pytest.approx(hb["tone_dbm"], abs=0.05)
    assert e["im3_low_dbc"] == pytest.approx(hb["im3_low_dbm"] - hb["tone_dbm"], abs=0.2) and e["im3_high_dbc"] == pytest.approx(hb["im3_high_dbm"] - hb["tone_dbm"], abs=0.2)


def test_a_bias_with_a_large_capacitor_sags_behind_a_pulse():
    c = Circuit(example("lna_2g4"))
    quick = envelope.envelope(c, 2.4e9, -40, "pulse", 1e6, order=3)
    assert abs(quick["droop_db"]) < 0.2 and quick["mean"]["dc_w"] > 0
    driven = envelope.envelope(c, 2.4e9, -10, "pulse", 1e6, order=3)
    assert driven["memory_percent"] > 5 * max(quick["memory_percent"], 0.1)


def test_a_modulated_signal_has_the_power_asked_for_and_little_error_when_small():
    r = service.act("envelope", example("power_amplifier_1ghz"), {"f": "1G", "pin": -20, "signal": "16qam", "rate": "1M"})
    assert r["mean"]["pin_dbm"] == pytest.approx(-20, abs=1e-6) and r["evm_percent"] < 1 and len(r["points"]) == 32
    with pytest.raises(DesignError):
        service.act("envelope", example("power_amplifier_1ghz"), {"f": "1M", "signal": "pulse", "rate": "1M"})


@pytest.mark.parametrize("name, f, dbm", [("power_amplifier_1ghz", 1e9, -30), ("lna_2g4", 2.4e9, -45)])
def test_volterra_is_harmonic_balance_for_small_signals(name, f, dbm):
    c = Circuit(example(name))
    v, hb = envelope.volterra(c, f, f + 2e6, dbm), nonlinear.two_tone(c, f, f + 2e6, dbm, 5)
    assert v["tone_dbm"] == pytest.approx(hb["tone_dbm"], abs=0.05) and v["im3_low_dbm"] == pytest.approx(hb["im3_low_dbm"], abs=0.2) and v["im3_high_dbm"] == pytest.approx(hb["im3_high_dbm"], abs=0.2)
    assert sum(s["percent"] for s in v["shares"]) == pytest.approx(100, abs=0.5) and v["small"]
    assert not envelope.volterra(c, f, f + 2e6, 10)["small"]


# -- parts, antennas, standards, files --------------------------------------------------------------------------------------------------
def test_ideal_parts_become_chips():
    d = {"parts": [{"id": "L1", "type": "L", "nodes": ["a", "b"], "l": "5.7n"}, {"id": "C1", "type": "C", "nodes": ["b", "0"], "c": "x"}, {"id": "C2", "type": "C", "nodes": ["b", "0"], "c": "100p"}],
         "ports": [{"node": "a"}, {"node": "b"}], "variables": {"x": {"value": "1.1p", "min": "0.5p", "max": "2p"}}}
    r = library.realise(d, "0402", "wound", "E24", 2.4e9)
    parts = {p["id"]: p for p in r["parts"]}
    assert parts["L1"]["l"] == "5.6n" and parts["C1"]["c"] == "x" and any("C2" in n for n in r["notes"])
    assert Circuit({**d, "parts": r["parts"]}).solve([2.4e9]).s.shape == (1, 2, 2)
    with pytest.raises(DesignError):
        library.realise({**d, "parts": r["parts"]})


def test_antennas_from_the_books():
    horn = antennas.horn(11e9, 22.6, 0.02286, 0.01016)                                          # Balanis, example 13.6
    assert horn["chi"] == pytest.approx(11.1157, abs=0.002)
    assert antennas.round_patch(10e9, 2.2, 1.588e-3, 0.0009)["radius"] == pytest.approx(5.25e-3, rel=0.002)              # example 14.4
    for kind in antennas.KINDS:
        assert service.tool("antenna", {"kind": kind, "f": "2.45G"})["rows"]
    for kind in antennas.STUDIES:
        m = antennas.model(kind, service.antenna_args({"f": "2.45G"}))
        assert m["ports"] and all(a < b for _, low, high in m["boxes"] for a, b in zip(low, high))


def test_a_transmitter_against_a_standard():
    good = service.act("standard", {}, {"standard": "wifi-16qam", "pin": -10, "gain": 20, "op1db": 26})
    bad = service.act("standard", {}, {"standard": "lte-16qam", "pin": -4, "gain": 25, "op1db": 20})
    assert all(q["met"] for q in good["checks"]) and [q["what"] for q in bad["checks"]] == ["EVM", "Next channel", "Mean output"] and not all(q["met"] for q in bad["checks"])


def test_ipc2581_and_odb_carry_the_copper():
    d = {**example("lowpass_1ghz"), "id": "low & pass"}
    x = xml.dom.minidom.parseString(service.act("export", d, {"format": "ipc2581"})["text"])
    shape = service.act("layout", d)
    assert len(x.getElementsByTagName("Contour")) == len(shape["shapes"]) + 1 and len(x.getElementsByTagName("Hole")) == len(shape["vias"])
    r = service.act("export", d, {"format": "odb"})
    with tarfile.open(fileobj=io.BytesIO(base64.b64decode(r["base64"]))) as tar:
        names = [n.split("/", 1)[1] for n in tar.getnames()]
        top = tar.extractfile(next(m for m in tar if m.name.endswith("top/features"))).read().decode()
    assert {"matrix/matrix", "misc/info", "steps/pcb/profile", "steps/pcb/layers/drill/tools"} <= set(names)
    assert top.count("S P 0") == top.count("SE") == len(shape["shapes"]) and top.count("\nP ") == len(shape["vias"])


def test_the_openems_script_runs_with_a_stand_in(monkeypatch, tmp_path):
    """The script against stand-ins for openEMS and CSXCAD: it must draw every shape and write a file that reads back."""
    import sys
    import types
    drawn = []

    class Any_:
        def __getattr__(self, name):
            return lambda *a, **k: drawn.append((name, a)) or Any_()

    class Port:
        def __init__(self, n, z, excite):
            self.number, self.Z_ref, self.e = n, z, excite

        def CalcPort(self, path, f):  # noqa: N802
            self.uf_ref, self.uf_inc = np.full(len(f), 0.1 if self.e else 0.9) + 0j, np.ones(len(f)) + 0j

    class Ems(Any_):
        def __init__(self, **k):
            pass

        def AddLumpedPort(self, n, z, a, b, axis, excite, **k):  # noqa: N802
            assert a[2] == 0 and b[2] > 0 and axis == "z"
            return Port(n, z, excite)
    csx, ems, const = types.ModuleType("CSXCAD"), types.ModuleType("openEMS"), types.ModuleType("openEMS.physical_constants")
    csx.ContinuousStructure, ems.openEMS, const.C0, const.EPS0 = Any_, Ems, 299792458.0, 8.854e-12
    for m in (csx, ems, const):
        monkeypatch.setitem(sys.modules, m.__name__, m)
    monkeypatch.chdir(tmp_path)
    d = {**example("stub_bandstop"), "id": "stub"}
    text = service.act("export", d, {"format": "openems"})["text"]
    exec(compile(text, "stub_openems.py", "exec"), {"__name__": "__main__"})                 # noqa: S102
    assert sum(1 for name, _ in drawn if name == "AddPolygon") == 2 * len(service.act("layout", d)["shapes"])
    back = service.tool("file", {"name": "stub.s2p", "text": (tmp_path / "stub.s2p").read_text()})
    assert back["ports"] == 2 and back["s"]["s21"][0][0] == pytest.approx(0.9) and back["s"]["s11"][0][0] == pytest.approx(0.1)


def test_your_own_parts_folder(monkeypatch, tmp_path):
    from embeddyn.mechatronics.gui import rfdesign
    monkeypatch.setenv("EMBEDDYN_RF_DIR", str(tmp_path))
    text = "# GHz S RI R 50\n1 0 0 1 0 1 0 0 0\n2 0 0 1 0 1 0 0 0\n"
    assert rfdesign.keep({"name": "cap.s2p", "text": text})["library"] == ["cap.s2p"] and rfdesign.part_file("cap.s2p")["text"] == text
    assert rfdesign.keep({"name": "cap.s2p", "text": text + "3 0 0 1 0 1 0 0 0\n"}) == {"exists": "cap.s2p"}
    for bad in ("../cap.s2p", "cap.txt", ".s2p", "a/b.s2p"):
        with pytest.raises(ValueError):
            rfdesign.keep({"name": bad, "text": text})
    assert math.isfinite(len(rfdesign.status()["standards"]))


# -- the layout ----------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["diode_mixer", "lna_2g4", "lowpass_1ghz", "power_amplifier_1ghz", "stub_bandstop"])
def test_an_untouched_layout_joins_every_node_and_shorts_none(name):
    assert service.act("layout", example(name))["checks"] == []


def test_a_strip_is_no_pad_and_the_field_study_finds_the_pads():
    doc = example("lowpass_1ghz")
    shapes = service.act("layout", doc)["shapes"]
    assert any("lead" in s for s in shapes) and all("pin" not in s for s in shapes if "lead" in s)
    assert {p["name"] for p in rffield.layout_model(doc)["lumped"]} == {p["id"] for p in doc["parts"] if p["type"] in ("L", "C", "R")}


def test_a_ground_via_in_a_signal_line_is_a_short():
    doc = {**example("stub_bandstop"), "layout": {"vias": [{"id": "via1", "x": 4, "y": 0, "d": 0.3}]}}
    assert [c["text"] for c in service.act("layout", doc)["checks"]] == ["the via via1 connects TL0 to ground"]


def test_pads_of_two_nodes_on_each_other_are_a_short():
    doc = example("lowpass_1ghz")
    at = {p["id"]: p["at"] for p in service.act("layout", doc)["parts"]}
    one, two = "L1", "L2"
    x, y, turn = at[one]
    doc["layout"] = {"parts": {two: {"at": [x * 1e3, y * 1e3, math.degrees(turn) + 180]}}}
    assert any(c["kind"] == "short" and one in c["text"] and two in c["text"] for c in service.act("layout", doc)["checks"])


def test_a_closed_loop_of_lines_meets_itself():
    doc = {"substrate": {"er": 3.66, "h": "0.508mm"}, "sweep": {"start": "1G", "stop": "3G", "points": 5}, "ports": [{"node": "a"}, {"node": "b"}],
           "parts": [{"id": "T1", "type": "MLIN", "nodes": ["a", "b"], "w": "1mm", "l": "20mm"}, {"id": "T2", "type": "MLIN", "nodes": ["b", "a"], "w": "0.5mm", "l": "40mm"}]}
    assert service.act("layout", doc)["checks"] == []
    doc["parts"][1]["l"] = "12mm"
    assert any("too short" in c["text"] for c in service.act("layout", doc)["checks"])


def test_a_section_with_a_slip_of_units_is_refused():
    with pytest.raises(DesignError, match="units"):
        service.tool("section", {"layers": [{"h": "0.5"}], "strips": [{"w": "0.3m"}], "f": "1G"})


@pytest.mark.parametrize("name", ["lna_2g4", "stub_bandstop"])
def test_the_kicad_footprint_reads_back_as_the_same_copper(name, tmp_path):
    shape = service.act("layout", example(name))
    text = service.act("export", example(name), {"format": "kicad"})["text"].replace('(layer "F.Cu")\n', '(layer "F.Cu")\n  (at 50 40)\n', 1)
    (tmp_path / "b.kicad_pcb").write_text("(kicad_pcb (version 20240108) (general (thickness 1.6))\n(layers (0 \"F.Cu\" signal) (31 \"B.Cu\" signal))\n" + text + ")\n")
    board = kicad_pcb.read(tmp_path / "b.kicad_pcb")
    assert len(board.holes) == len(shape["vias"])
    points = [(x * 1e3, y * 1e3) for s in shape["shapes"] for x, y in s["points"]]
    drawn = []
    for o in board.layers[("copper", "top")].objects:
        drawn += [p for c in getattr(o, "contours", None) or [getattr(o, "points", [])] for p in c]
    for x, y in points:
        assert any(math.dist(p, q) < 2e-3 for p in drawn for q in ((50 + x, 40 - y), (50 + x, -(40 - y))))
