"""Signals and power of a KiCad board (rf/board), held against values that can be worked out by hand."""
from __future__ import annotations

import json
import math
import re

import numpy as np
import pytest

from embeddyn.rf.board import cross, power, report, service
from embeddyn.rf.board.model import BoardError, read
from embeddyn.rf.board.signals import Analysis, partner
from embeddyn.rf.design import lines

RHO = 1.724e-8 * (1 + 0.00393 * 5)


def board(tmp_path, body, nets=("", "GND", "A", "B", "D+", "D-", "+3V3"), layers=2, h=0.2, pro=None, t=0.035):
    """Two layers ``h`` apart (or four), without solder mask."""
    diel = '(layer "d{0}" (type "core") (thickness {1}) (epsilon_r 4.3) (loss_tangent 0.02))'
    names = ["F.Cu", "B.Cu"] if layers == 2 else ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
    stack = " ".join(f'(layer "{n}" (type "copper") (thickness {t}))' + (diel.format(i + 1, h) if i < len(names) - 1 else "") for i, n in enumerate(names))
    ids = {"F.Cu": 0, "In1.Cu": 1, "In2.Cu": 2, "B.Cu": 31}
    text = (f'(kicad_pcb (version 20240108) (generator "test") (general (thickness 1.6)) (layers {" ".join(f"({ids[n]} {json.dumps(n)} signal)" for n in names)} (44 "Edge.Cuts" user))\n(setup (stackup {stack}))\n'
            + "\n".join(f'(net {i} "{n}")' for i, n in enumerate(nets)) + "\n" + re.sub(r"@(\S+?)@", lambda m: f"(net {nets.index(m[1])})", body) + "\n)")
    path = tmp_path / "t.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    if pro:
        path.with_suffix(".kicad_pro").write_text(json.dumps(pro), encoding="utf-8")
    return read(path)


def seg(net, x0, y0, x1, y1, w=0.35, layer="F.Cu"):
    return f'(segment (start {x0} {y0}) (end {x1} {y1}) (width {w}) (layer "{layer}") @{net}@)\n'


def pad(ref, x, y, net, size=0.3, value="X", layer="F.Cu"):
    return f'(footprint "f:{ref}" (layer "{layer}") (at {x} {y}) (property "Reference" "{ref}" (at 0 0) (layer "F.SilkS")) (property "Value" "{value}" (at 0 0) (layer "F.Fab")) (pad "1" smd rect (at 0 0) (size {size} {size}) (layers "{layer}") @{net}@))\n'.replace(f"@{net}@", f'(net 1 "{net}")')


def two(ref, value, x, y, one, other, name="Resistor_SMD:R_0402"):
    return f'(footprint "{name}" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}" (at 0 0) (layer "F.SilkS")) (property "Value" "{value}" (at 0 0) (layer "F.Fab")) (pad "1" smd rect (at -0.5 0) (size 0.3 0.3) (layers "F.Cu") (net 1 "{one}")) (pad "2" smd rect (at 0.5 0) (size 0.3 0.3) (layers "F.Cu") (net 1 "{other}")))\n'


def zone(net, layer, x0, y0, x1, y1):
    pts = f"(xy {x0} {y0}) (xy {x1} {y0}) (xy {x1} {y1}) (xy {x0} {y1})"
    return f'(zone @{net}@ (net_name "{net}") (layer "{layer}") (polygon (pts {pts})) (filled_polygon (layer "{layer}") (pts {pts})))\n'


GROUND = zone("GND", "B.Cu", -10, -20, 80, 20)


def signal(a, name):
    return report.signal(a, next(s for s in a.signals() if s["id"] == name), True)


# -- traces -------------------------------------------------------------------------------------------------------------------------------
def test_a_trace_has_the_impedance_length_and_delay_of_the_formula(tmp_path):
    b = board(tmp_path, GROUND + pad("U1", 0, 0, "A") + seg("A", 0, 0, 30, 0) + seg("A", 30, 0, 30, 10) + pad("U2", 30, 10, "A"))
    s = signal(Analysis(b), "A")
    line = lines.microstrip(0.35e-3, lines.Substrate(er=4.3, h=0.2e-3, t=35e-6, tand=0.02), 1e9)
    z, eeff = float(line.z0[0]), float(line.eeff[0])
    assert s["length"] == pytest.approx(40, abs=0.01) and s["z"] == pytest.approx(z, rel=0.02) and s["delay_ps"] == pytest.approx(0.04 * math.sqrt(eeff) / lines.C0 * 1e12, rel=0.02)
    assert {s["from"], s["to"]} == {"U1.1", "U2.1"} and not s["stub"]


def test_width_for_an_impedance_gives_that_impedance(tmp_path):
    b = board(tmp_path, GROUND)
    for target, gap in ((50, 0), (75, 0), (90, 0.15), (100, 0.2)):
        w = cross.width_for(b, target, "F.Cu", None, "B.Cu", gap)
        assert cross.solve(b, "F.Cu", (w, w) if gap else (w,), (gap,) if gap else (), None, "B.Cu")["z"] == pytest.approx(target, rel=0.01)
    assert cross.width_for(b, 300, "F.Cu", None, "B.Cu") is None


def test_the_bottom_side_and_the_inside_are_solved_as_they_lie(tmp_path):
    b = board(tmp_path, zone("GND", "In1.Cu", -10, -20, 80, 20) + zone("GND", "In2.Cu", -10, -20, 80, 20), layers=4)
    top, bottom = (cross.solve(b, layer, (0.35,), (), up, down)["z"] for layer, up, down in (("F.Cu", None, "In1.Cu"), ("B.Cu", "In2.Cu", None)))
    assert top == pytest.approx(bottom, rel=1e-3)
    inside = cross.solve(b, "In1.Cu", (0.1,), (), "F.Cu", "In2.Cu")
    assert inside["eeff"] == pytest.approx(4.3, rel=0.02) and inside["z"] == pytest.approx(float(lines.stripline(0.1e-3, lines.Substrate(er=4.3, h=0.435e-3, t=35e-6, tand=0.02), 1e9).z0[0]), rel=0.03)


def test_branches_series_parts_and_open_ends(tmp_path):
    b = board(tmp_path, GROUND + pad("U1", 0, 0, "A") + seg("A", 0, 0, 9.5, 0) + two("R1", "33", 10, 0, "A", "B") + seg("B", 10.5, 0, 40, 0) + pad("U2", 40, 0, "B") + seg("B", 20, 0, 20, 5))
    a = Analysis(b)
    s = signal(a, "A")
    assert s["parts"] == ["R1"] and s["length"] == pytest.approx(39, abs=0.01) and s["stub"] == pytest.approx(5, abs=0.02)
    b = board(tmp_path, GROUND + pad("U1", 0, 0, "A") + seg("A", 0, 0, 10, 0) + seg("A", 12, 0, 40, 0) + pad("U2", 40, 0, "A"))
    s = signal(Analysis(b), "A")
    assert not s["routed"] and not s["whole"]


def test_a_trace_over_a_gap_and_a_via_without_ground_are_found(tmp_path):
    rule = {"signals": {"A": {"kind": "clock"}}}
    b = board(tmp_path, zone("GND", "B.Cu", -5, -5, 18, 5) + zone("GND", "B.Cu", 22, -5, 45, 5) + pad("U1", 0, 0, "A") + seg("A", 0, 0, 40, 0) + pad("U2", 40, 0, "A"))
    s = signal(Analysis(b, rule), "A")
    assert s["bare"] == pytest.approx(4, abs=0.5) and s["verdict"] == "bad" and "no plane" in s["found"][0]["text"]
    planes = zone("GND", "In1.Cu", -10, -20, 80, 20) + zone("GND", "In2.Cu", -10, -20, 80, 20)
    via = lambda net, x: f'(via (at {x} 0) (size 0.5) (drill 0.25) (layers "F.Cu" "B.Cu") @{net}@)\n'                   # noqa: E731
    way = planes + pad("U1", 0, 0, "A") + seg("A", 0, 0, 20, 0) + via("A", 20) + seg("A", 20, 0, 40, 0, layer="B.Cu") + pad("U2", 40, 0, "A", layer="B.Cu")
    said = lambda s: any("without a ground via" in f["text"] for f in s["found"])                                           # noqa: E731
    lone = signal(Analysis(board(tmp_path, way, layers=4), rule), "A")
    assert lone["vias"] == 1 and said(lone) and lone["length"] == pytest.approx(40 + 0.6 + 0.07 + 0.035, abs=0.04)
    assert not said(signal(Analysis(board(tmp_path, way + via("GND", 21), layers=4), rule), "A"))


def test_names_of_pairs():
    nets = {"USB_DP", "USB_DM", "/D+", "/D-", "TX1_P", "TX1_N", "CLKP", "CSI_P0", "CSI_N0", "LVDS_P_1", "LVDS_N_1", "MP3"}
    assert [partner(n, nets) for n in ("USB_DP", "/D+", "TX1_P", "CSI_P0", "LVDS_P_1")] == ["USB_DM", "/D-", "TX1_N", "CSI_N0", "LVDS_N_1"]
    assert partner("CLKP", nets) is None and partner("MP3", nets) is None


def test_a_pair_is_solved_as_a_pair_and_its_skew_is_said(tmp_path):
    w, gap = 0.2, 0.15
    pitch = w + gap
    more = seg("D-", 20, pitch, 20, 3, w) + seg("D-", 20, 3, 21, 3, w) + seg("D-", 21, 3, 21, pitch, w)
    b = board(tmp_path, GROUND + pad("J1", 0, 0, "D+", 0.1) + pad("J2", 0, pitch, "D-", 0.1) + seg("D+", 0, 0, 40, 0, w) + seg("D-", 0, pitch, 20, pitch, w) + more + seg("D-", 21, pitch, 40, pitch, w) + pad("U1", 40, 0, "D+", 0.1) + pad("U2", 40, pitch, "D-", 0.1), t=0.002)
    s = signal(Analysis(b), "D+")
    assert s["mate"] == "D-" and s["z_min"] == pytest.approx(2 * float(lines.coupled_microstrip(w * 1e-3, gap * 1e-3, lines.Substrate(er=4.3, h=0.2e-3, t=2e-6, tand=0.02), 1e8)[1].z0[0]), rel=0.03)
    assert s["skew_mm"] == pytest.approx(-2 * (3 - pitch), abs=0.02) and any("Make D+" in f["text"] for f in s["found"])


def test_groups_say_how_much_to_add(tmp_path):
    nets = ("", "GND", "QSPI_D0", "QSPI_D1")
    b = board(tmp_path, GROUND + "".join(pad(f"U{i}", 0, 5 * i, f"QSPI_D{i}") + seg(f"QSPI_D{i}", 0, 5 * i, x, 5 * i) + pad(f"V{i}", x, 5 * i, f"QSPI_D{i}") for i, x in ((0, 60), (1, 20))), nets)
    g = report.table(Analysis(b))["groups"]
    assert len(g) == 1 and not g[0]["ok"] and {m["id"]: round(m["add_mm"], 1) for m in g[0]["members"]} == {"QSPI_D0": 0.0, "QSPI_D1": 40.0}


def test_the_projects_net_classes_are_read(tmp_path):
    b = board(tmp_path, GROUND + seg("A", 0, 0, 5, 0), pro={"net_settings": {"classes": [{"name": "Default"}, {"name": "Fast"}], "netclass_patterns": [{"netclass": "Fast", "pattern": "A*"}]}})
    assert b.net_class.get("A") == "Fast"


# -- waveforms ---------------------------------------------------------------------------------------------------------------------------
def test_reflections_are_those_of_the_impedances(tmp_path):
    b = board(tmp_path, GROUND + pad("U1", -5, 0, "A") + seg("A", -5, 0, 75, 0) + pad("U2", 75, 0, "A"))
    a = Analysis(b, {"signals": {"A": {"kind": "rf"}}})
    s = next(q for q in a.signals() if q["id"] == "A")
    z = signal(a, "A")["z"]
    w = report.waves(a, s, {"rate": 1e8, "rise": 5e-11, "source": z, "load": z, "input_pf": 0, "swing": 2})
    assert w["edge"]["settled"] == pytest.approx(1, rel=0.03) and w["edge"]["over"] < 0.02 and w["eye"]["open"] > 0.95
    middle = w["tdr"]["z"][len(w["tdr"]["z"]) // 3]
    assert middle == pytest.approx(z, rel=0.03)
    w = report.waves(a, s, {"rate": 1e8, "rise": 5e-11, "source": z / 4, "load": 1e6, "input_pf": 0, "swing": 1})             # rings to 2·Z/(Z+Rs)
    assert w["edge"]["over"] == pytest.approx(0.6, abs=0.05)
    with pytest.raises(BoardError, match="rate"):
        report.waves(a, s, {"rate": "fast"})


def test_loss_is_that_of_the_line(tmp_path):
    b = board(tmp_path, GROUND + pad("U1", -5, 0, "A") + seg("A", -5, 0, 75, 0) + pad("U2", 75, 0, "A"))
    a = Analysis(b, {"signals": {"A": {"kind": "rf"}}})
    s = next(q for q in a.signals() if q["id"] == "A")
    q = cross.solve(b, "F.Cu", (0.35,), (), None, "B.Cu")
    w = report.waves(a, s, {"rate": 2e9, "input_pf": 0})
    assert -w["loss"]["at_rate"] == pytest.approx((q["copper"] + q["plastic"]) * 0.08 * 8.686, abs=0.06)


def test_neighbours_give_noise_that_falls_with_distance(tmp_path):
    def near(gap):
        b = board(tmp_path, GROUND + seg("A", 0, 0, 70, 0) + seg("B", 0, 0.35 + gap, 70, 0.35 + gap))
        return Analysis(b).neighbours(["A"], 1e-10)[0]
    one, two_ = near(0.2), near(0.6)
    assert one["length"] == pytest.approx(70, rel=0.03) and one["gap"] == pytest.approx(0.2, abs=0.02) and one["near"] > 3 * two_["near"] > 0


# -- supplies ----------------------------------------------------------------------------------------------------------------------------
def test_copper_has_the_resistance_of_its_size(tmp_path):
    body = pad("J1", 0, 0, "+3V3") + pad("U1", 50, 0, "+3V3")
    narrow = power.dc(Analysis(board(tmp_path, body + seg("+3V3", 0, 0, 50, 0, 0.5))), {"net": "+3V3", "source": "J1", "loads": [{"ref": "U1", "amps": 2}]})
    assert narrow["rows"][0]["supply_mv"] == pytest.approx(2e3 * RHO * 0.05 / (0.5e-3 * 0.035e-3), rel=0.02)
    assert narrow["supply"]["tracks"][0]["amps"] == pytest.approx(2, rel=1e-3)
    wide = power.dc(Analysis(board(tmp_path, f'(footprint "x" (layer "F.Cu") (at 0 0) (property "Reference" "J1" (at 0 0) (layer "F.SilkS")) (pad "1" smd rect (at 0.5 0) (size 1 10) (layers "F.Cu") (net 1 "+3V3")))\n(footprint "x" (layer "F.Cu") (at 40 0) (property "Reference" "U1" (at 0 0) (layer "F.SilkS")) (pad "1" smd rect (at -0.5 0) (size 1 10) (layers "F.Cu") (net 1 "+3V3")))\n' + zone("+3V3", "F.Cu", 0, -5, 40, 5))),
                    {"net": "+3V3", "source": "J1", "loads": [{"ref": "U1", "amps": 5}]})
    assert wide["rows"][0]["supply_mv"] == pytest.approx(5e3 * RHO * 0.038 / (10e-3 * 0.035e-3), rel=0.03)                 # the pads short 1 mm at each end


def test_an_open_supply_and_wrong_answers_are_said(tmp_path):
    a = Analysis(board(tmp_path, pad("J1", 0, 0, "+3V3") + pad("U1", 50, 0, "+3V3") + seg("+3V3", 0, 0, 20, 0) + seg("+3V3", 25, 0, 50, 0)))
    for given, text in (({"source": "J1", "loads": [{"ref": "U1", "amps": 1}]}, "not connected"), ({"source": "J1", "loads": []}, "how much current"), ({"source": "", "loads": []}, "feeds"), ({"source": "J1", "loads": [{"ref": "U1", "amps": "x"}]}, "not a number")):
        with pytest.raises(BoardError, match=text):
            power.dc(a, {"net": "+3V3", **given})


def test_two_planes_are_a_capacitor_and_a_capacitor_resonates(tmp_path):
    planes = zone("+3V3", "In1.Cu", 0, 0, 60, 40) + zone("GND", "In2.Cu", 0, 0, 60, 40)
    ic = pad("U1", 30, 20, "+3V3")
    given = {"net": "+3V3", "load": "U1", "vrm_r": 1e4, "vrm_f": 100, "top": 1e8}
    a = Analysis(board(tmp_path, planes + ic, layers=4))
    bare = power.ac(a, given)
    farad = 8.854e-12 * 4.3 * 60e-3 * 40e-3 / 0.2e-3
    assert bare["plane"]["farad"] == pytest.approx(farad, rel=0.02)
    f, z = np.array(bare["f"]), np.array(bare["z"])
    at = int(np.argmin(abs(f - 3e7)))
    assert z[at] == pytest.approx(1 / (2 * math.pi * f[at] * farad), rel=0.05)
    assert bare["plane"]["resonance"] == pytest.approx(3e8 / (2 * 0.06 * math.sqrt(4.3)), rel=0.02)
    with_c = power.ac(Analysis(board(tmp_path, planes + ic + two("C1", "100n", 30, 24, "+3V3", "GND", "Capacitor_SMD:C_0402"), layers=4)), given)
    c, z = with_c["caps"][0], np.array(with_c["z"])
    low = (f < 5e7)
    assert c["farad"] == pytest.approx(1e-7) and f[low][np.argmin(z[low])] == pytest.approx(c["own"], rel=0.06)


def test_suggested_capacitors_bring_it_under_the_target():
    a = Analysis(read(service.EXAMPLE))
    r = power.ac(a, {"net": "+3V3", "load": "U1", "source": "U2", "step": 0.5, "top": 5e7})
    band = np.array(r["f"]) <= r["top"]
    assert not r["ok"] and r["add"]["ok"] and max(np.array(r["add"]["z"])[band]) <= r["target"]


# -- the page and KiCad ------------------------------------------------------------------------------------------------------------------
def test_the_example_shows_its_faults_and_rules_are_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_RF_DIR", str(tmp_path / "rf"))
    where = {"path": str(service.EXAMPLE)}
    got = json.loads(json.dumps(service.plain(service.act("open", where)), allow_nan=False))
    by = {s["id"]: s for s in got["signals"]}
    assert by["USB_DP"]["verdict"] == "bad" and by["RF_IN"]["verdict"] == "good" and by["SENS_CLK"]["verdict"] == "bad" and not got["groups"][0]["ok"]
    assert {s["net"]: (s["source"], s["volts"]) for s in got["supplies"]} == {"+3V3": ("U2", 3.3), "VBUS": ("J1", 5.0)}
    service.act("rule", {**where, "signal": "USB_DP", "rule": {"kind": "usb2", "skew": 12}})
    service._open.clear()
    assert {s["id"]: s for s in service.act("open", where)["signals"]}["USB_DP"]["verdict"] == "good"
    with pytest.raises(BoardError):
        service.act("rule", {**where, "signal": "USB_DP", "rule": {"z": -5}})
    text = service.act("rules_file", where)["text"]
    assert text.startswith("(version 1)") and text.count("(") == text.count(")") and "diff_pair_gap" in text and "(constraint skew (max 12mm))" in text


def test_files_that_are_no_board_are_refused(tmp_path):
    bad = tmp_path / "x.kicad_pcb"
    bad.write_text("(kicad_sch (version 1))", encoding="utf-8")
    for path in (bad, tmp_path / "none.kicad_pcb"):
        with pytest.raises(BoardError):
            service.act("open", {"path": str(path)})
