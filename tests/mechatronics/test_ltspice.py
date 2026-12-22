"""LTspice drawings: connections, turned symbols, directives, and a run of the result."""
from __future__ import annotations

import pytest

from embeddyn.mechatronics.adapters.ngspice_shared import NgspiceError, find_library
from embeddyn.mechatronics.importer import ltspice, spice_lab

try:
    find_library()
    HAVE = True
except (NgspiceError, OSError):
    HAVE = False
needs_ngspice = pytest.mark.skipif(not HAVE, reason="libngspice is not installed")

# a common emitter stage: a source at the left, the transistor's base on the middle of a wire, a capacitor lying down
AMP = """Version 4
SHEET 1 880 680
WIRE 160 0 0 0
WIRE 320 0 160 0
WIRE 160 128 160 80
WIRE 256 128 160 128
WIRE 320 80 320 96
WIRE 160 128 160 160
WIRE 96 128 160 128
WIRE 32 128 -64 128
FLAG 0 96 0
FLAG 0 0 VCC
FLAG 0 16 VCC
FLAG 160 240 0
FLAG 320 256 0
FLAG -64 208 0
FLAG 320 96 out
SYMBOL voltage 0 0 R0
SYMATTR InstName V1
SYMATTR Value 12
SYMBOL res 144 -16 R0
SYMATTR InstName R1
SYMATTR Value 100k
SYMBOL res 304 -16 R0
SYMATTR InstName Rc
SYMATTR Value 4k7
SYMBOL res 144 144 R0
SYMATTR InstName R2
SYMATTR Value 20k
SYMBOL npn 256 80 R0
SYMATTR InstName Q1
SYMATTR Value 2N3904
SYMBOL res 304 160 R0
SYMATTR InstName Re
SYMATTR Value 1k
SYMBOL cap 96 112 R90
SYMATTR InstName C1
SYMATTR Value 1u
SYMBOL voltage -64 112 R0
SYMATTR InstName V2
SYMATTR Value SINE(0 10m 1k)
SYMATTR Value2 AC 1
TEXT 0 300 Left 2 !.tran 5m\\n.meas gain PARAM 1
TEXT 0 340 Left 2 ;a remark
"""


def cards(text: str) -> dict[str, list[str]]:
    return {line.split()[0]: line.split()[1:] for line in text.splitlines() if line and line[0].isalpha()}


def test_connections_of_a_drawing(tmp_path):
    path = tmp_path / "amp.asc"
    path.write_text(AMP.replace("WIRE 320 80 320 96", "WIRE 320 80 320 80").replace("FLAG 320 96 out", "FLAG 320 80 out"), encoding="utf-16")
    made = ltspice.netlist(path)
    found = cards(made.text)
    assert found["V1"] == ["VCC", "0", "12"]
    base = found["R1"][1]
    assert found["R1"][0] == "VCC" and found["R2"][:2] == [base, "0"] and found["Rc"][:2] == ["VCC", "out"]
    assert found["Q1"][:2] == ["out", base] and found["Q1"][3] == "2N3904"
    assert found["Re"][0] == found["Q1"][2] and found["Re"][1] == "0"
    assert set(found["C1"][:2]) == {base, found["V2"][0]} and found["V2"][2:] == ["SINE(0", "10m", "1k)", "AC", "1"]
    assert ".tran 5m" in made.text and ".meas gain PARAM 1" in made.text and "remark" not in made.text
    assert ".model 2N3904 NPN(" in made.text and any("2N3904" in note for note in made.notes)
    assert not any("touches no wire" in note for note in made.notes), made.notes


@needs_ngspice
def test_the_drawing_runs(tmp_path):
    path = tmp_path / "amp.asc"
    path.write_text(AMP.replace("WIRE 320 80 320 96", "WIRE 320 80 320 80").replace("FLAG 320 96 out", "FLAG 320 80 out"))
    result = spice_lab.run(ltspice.netlist(path).text, ".ac dec 20 10 100k")
    x, y = result.trace("V(out)")
    assert abs(y[len(y) // 2]) == pytest.approx(4.7, rel=0.04), "the gain of the stage is Rc/Re"


def test_turning_and_mirroring():
    assert [ltspice.turned((16, 96), t) for t in ("R0", "R90", "R180", "R270", "M0", "M90", "M180", "M270")] == [
        (16, 96), (-96, 16), (-16, -96), (96, -16), (-16, 96), (-96, -16), (16, -96), (96, 16)]


def test_a_symbol_file_counts_more_and_an_unknown_one_is_asked_for(tmp_path):
    path = tmp_path / "x.asc"
    path.write_text("Version 4\nSYMBOL My\\\\amp 0 0 R0\nSYMATTR InstName U1\nFLAG 0 0 a\nFLAG 64 0 b\n")
    with pytest.raises(ltspice.LtspiceError, match="amp.asy"):
        ltspice.netlist(path)
    folder = tmp_path / "sym" / "my"
    folder.mkdir(parents=True)
    (folder / "AMP.asy").write_text("Version 4\nSymbolType CELL\nSYMATTR Prefix X\nSYMATTR Value AMP5\nPIN 64 0 NONE 0\nPINATTR PinName out\nPINATTR SpiceOrder 2\nPIN 0 0 NONE 0\nPINATTR PinName in\nPINATTR SpiceOrder 1\n")
    made = ltspice.netlist(path)
    assert cards(made.text)["XU1"] == ["a", "b", "AMP5"]
    assert any("AMP5 is missing" in note for note in made.notes)


def test_a_block_becomes_a_subcircuit(tmp_path):
    (tmp_path / "half.asy").write_text("Version 4\nSymbolType BLOCK\nPIN 0 0 NONE 0\nPINATTR PinName a\nPINATTR SpiceOrder 1\nPIN 0 64 NONE 0\nPINATTR PinName b\nPINATTR SpiceOrder 2\n")
    (tmp_path / "half.asc").write_text("Version 4\nFLAG 16 16 a\nFLAG 16 96 b\nSYMBOL res 0 0 R0\nSYMATTR InstName R1\nSYMATTR Value 1k\n")
    (tmp_path / "top.asc").write_text("Version 4\nFLAG 0 0 in\nFLAG 0 64 0\nSYMBOL half 0 0 R0\nSYMATTR InstName X1\n")
    text = ltspice.netlist(tmp_path / "top.asc").text
    assert "X1 in 0 half" in text and ".subckt half a b\nR1 a b 1k\n.ends half" in text


def test_not_a_drawing(tmp_path):
    (tmp_path / "x.asc").write_text("hello")
    with pytest.raises(ltspice.LtspiceError, match="not an LTspice drawing"):
        ltspice.netlist(tmp_path / "x.asc")
