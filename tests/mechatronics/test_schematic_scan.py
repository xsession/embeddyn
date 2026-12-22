"""Schematic scan: netlists from printed schematics (vector PDF, and the same page as a picture).

The tests draw a small schematic as a PDF by hand, so the right answer is known:

    VIN ---[R1 10k]---+--- VOUT              SENSE ---+
                      |                               |   (crosses the VOUT wire without a dot)
                     === C1 100n                    [R2 1k]
                      |                               |
                     GND                             GND

Expected nets: VIN {R1.1}, VOUT {R1.2, C1.1}, GND {C1.2, R2.2} (two ground symbols, one net), SENSE {R2.1}.
They need MuPDF's ``mutool``; the picture test also needs ``tesseract``.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from embeddyn.mechatronics.importer.kicad_netlist import Component, Net, Netlist, Node, read_netlist
from embeddyn.mechatronics.importer.schematic_scan import scan, scan_to_files
from embeddyn.mechatronics.importer.schematic_scan.assemble import write_kicad_netlist
from embeddyn.mechatronics.importer.schematic_scan.compare import compare

needs_mutool = pytest.mark.skipif(not shutil.which("mutool"), reason="mutool (MuPDF tools) not installed")
needs_ocr = pytest.mark.skipif(not (shutil.which("mutool") and shutil.which("tesseract")),
                               reason="mutool and tesseract needed")

W, H = 400, 300


def _pdf(path: Path, ops: list[str]) -> Path:
    """A one-page PDF (W x H points) with the given content stream operators and Helvetica as /F1."""
    content = "\n".join(ops).encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] /Contents 4 0 R "
        f"/Resources << /Font << /F1 5 0 R >> >> >>".encode(),
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for o in offsets:
        out += b"%010d 00000 n \n" % o
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    path.write_bytes(bytes(out))
    return path


def _line(x1, y1, x2, y2):
    return f"{x1} {H - y1} m {x2} {H - y2} l S"


def _rect(x0, y0, x1, y1):
    return f"{x0} {H - y1} {x1 - x0} {y1 - y0} re S"


def _text(x, y, size, s):
    """Text with its baseline at y (top-down coordinates)."""
    return f"BT /F1 {size} Tf {x} {H - y} Td ({s}) Tj ET"


def _dot(x, y, r=1.6):
    c = 0.552 * r
    y = H - y
    return (f"{x + r} {y} m {x + r} {y + c} {x + c} {y + r} {x} {y + r} c {x - c} {y + r} {x - r} {y + c} {x - r} {y} c "
            f"{x - r} {y - c} {x - c} {y - r} {x} {y - r} c {x + c} {y - r} {x + r} {y - c} {x + r} {y} c f")


def _ground(x, y):
    # stem end at (x, y); a triangle below it
    return f"{x - 8} {H - y} m {x + 8} {H - y} l {x} {H - y - 7} l h S"


def schematic_ops(size: float = 8) -> list[str]:
    return [
        "0.6 w 1 J",
        # VIN wire and label, R1 (horizontal) with its pin lines
        _line(40, 100, 95, 100), _text(45, 97, size, "VIN"),
        _line(95, 100, 100, 100), _rect(100, 95, 130, 105), _line(130, 100, 135, 100),
        _text(106, 91, size, "R1"), _text(106, 81, size, "10k"),
        # node: R1.2 -> dot -> C1, and on to the VOUT label
        _line(135, 100, 260, 100), _text(205, 97, size, "VOUT"), _dot(180, 100),
        _line(180, 100, 180, 140),
        _line(172, 140, 188, 140), _line(172, 146, 188, 146),      # C1 plates
        _text(192, 141, size, "C1"), _text(192, 151, size, "100n"),
        _line(180, 146, 180, 175), _ground(180, 175), _text(171, 193, size, "GND"),
        # SENSE: a wire crossing the VOUT wire without a dot, down to R2 and a second ground
        _line(230, 60, 290, 60), _text(250, 57, size, "SENSE"),
        _line(230, 60, 230, 140), _rect(226, 140, 234, 160), _line(230, 160, 230, 175),
        _text(238, 148, size, "R2"), _text(238, 158, size, "1k"),
        _ground(230, 175), _text(221, 193, size, "GND"),
    ]


def _nets(netlist: Netlist) -> dict[frozenset, str]:
    return {frozenset(f"{n.ref}.{n.pin}" for n in net.nodes): net.name for net in netlist.nets}


EXPECTED = {
    frozenset({"R1.1"}): "VIN",
    frozenset({"R1.2", "C1.1"}): "VOUT",
    frozenset({"C1.2", "R2.2"}): "GND",
    frozenset({"R2.1"}): "SENSE",
}


@needs_mutool
def test_vector_pdf(tmp_path):
    pdf = _pdf(tmp_path / "sch.pdf", schematic_ops())
    result = scan(pdf)
    assert {r: c.value for r, c in result.netlist.components.items()} == {"R1": "10k", "R2": "1k", "C1": "100n"}
    assert _nets(result.netlist) == EXPECTED


@needs_mutool
def test_files_round_trip(tmp_path):
    pdf = _pdf(tmp_path / "sch.pdf", schematic_ops())
    result, files = scan_to_files(pdf, tmp_path / "out")
    assert files["netlist"].exists() and files["report"].exists() and files["overlay1"].exists()
    again = read_netlist(files["netlist"])
    assert _nets(again) == EXPECTED
    assert set(again.components) == {"R1", "R2", "C1"}


@needs_ocr
def test_picture_of_the_page(tmp_path):
    # the same drawing with larger text, as a 300 dpi PNG: lines from pixels, text by OCR
    pdf = _pdf(tmp_path / "sch.pdf", schematic_ops(size=10))
    png = tmp_path / "sch.png"
    subprocess.run(["mutool", "draw", "-q", "-r", "300", "-o", str(png), str(pdf), "1"], check=True,
                   capture_output=True)
    result = scan(png, dpi=300)
    assert {"R1", "R2", "C1"} <= set(result.netlist.components)
    nets = _nets(result.netlist)
    # the connections are what matter (OCR may miss a label's name)
    assert set(nets) == set(EXPECTED)
    assert nets[frozenset({"C1.2", "R2.2"})] == "GND"


def test_compare_scores():
    def netlist(groups):
        n = Netlist(source=Path("x"))
        for name, nodes in groups.items():
            for ref, _ in nodes:
                n.components.setdefault(ref, Component(ref=ref))
            n.nets.append(Net(name=name, nodes=[Node(ref=r, pin=p) for r, p in nodes]))
        return n
    reference = netlist({"A": [("R1", "1"), ("U1", "3")], "B": [("R1", "2"), ("C1", "1"), ("U1", "4")]})
    same = compare(reference, reference)
    assert same.precision == 1.0 and same.recall == 1.0 and same.nets_exact == 2
    # a two-pin part read the other way round is matched when its numbers were guessed
    flipped = netlist({"A": [("R1", "2"), ("U1", "3")], "B": [("R1", "1"), ("C1", "1"), ("U1", "4")]})
    assert compare(flipped, reference, {"R1.1", "R1.2"}).recall == 1.0
    assert compare(flipped, reference).recall < 1.0


def test_netlist_writer_quotes(tmp_path):
    n = Netlist(source=Path("a b.pdf"))
    n.components["R1"] = Component(ref="R1", value='1"k')
    n.nets.append(Net(name="SPI2_!CS", nodes=[Node("R1", "1", "A")]))
    back = read_netlist(write_kicad_netlist(n, tmp_path / "x.net"))
    assert back.components["R1"].value == '1"k'
    assert back.nets[0].name == "SPI2_!CS" and back.nets[0].nodes[0].pin_name == "A"


@needs_mutool
def test_lab_scan_view(tmp_path):
    # the Lab's Scan tab: upload a PDF, get parts, nets and positions, fetch the overlay, import as a board
    import base64
    import json
    import threading
    import urllib.error
    import urllib.request

    from embeddyn.mechatronics.gui.server import serve

    server = serve(None, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def post(path, body):
        request = urllib.request.Request(f"{base}/api/{path}", data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read())
    try:
        pdf = _pdf(tmp_path / "sch.pdf", schematic_ops())
        result = post("scan/run", {"root": str(tmp_path), "uploads": [
            {"name": "my sch.pdf", "data": base64.b64encode(pdf.read_bytes()).decode()}]})
        assert result["out"] == str(tmp_path / ".embeddyn" / "scans" / "my_sch")
        assert {p["ref"]: p["value"] for p in result["parts"]} == {"C1": "100n", "R1": "10k", "R2": "1k"}
        assert {frozenset(f"{n['ref']}.{n['pin']}" for n in net["nodes"]) for net in result["nets"]} == set(EXPECTED)
        assert result["positions"]["R1.1"][0] == 1 and result["boxes"]["C1"][0] == 1
        overlay = result["pages"][0]["overlay"]
        with urllib.request.urlopen(f"{base}/api/scan/image?path={overlay}", timeout=10) as response:
            assert response.read(4) == b"\x89PNG"
        with pytest.raises(urllib.error.HTTPError):          # only the scan's own pictures are served
            urllib.request.urlopen(f"{base}/api/scan/image?path={pdf}", timeout=10)
        # by path, scored against itself
        again = post("scan/run", {"root": str(tmp_path), "paths": ["sch.pdf"], "out": "scan2",
                                  "reference": result["netlist"]})
        assert again["score"]["precision"] == 1.0 and again["score"]["recall"] == 1.0
        imported = post("scan/import", {"out": again["out"], "title": "rc"})
        assert imported["mcu"] is None and (tmp_path / "scan2" / "board" / "board.repl").exists()
    finally:
        server.shutdown()
        server.server_close()


# --- drawings of other tools: PADS' SCH2PDF, and assembly drawings -----------------------------------------------

def _pads_wire(x1, y1, x2, y2):
    """PADS prints a wire as a polygon that runs out and back over itself, filled and stroked, then as a line."""
    path = f"{x1} {H - y1} m {x1} {H - y1} l {x2} {H - y2} l {x1} {H - y1} l"
    return f"{path} f {path} S {_line(x1, y1, x2, y2)}"


def _pads_end(x, y):
    """The tiny filled square PADS puts on a wire's loose end."""
    return f"{x - 0.7} {H - y - 0.7} 1.4 1.4 re f {x - 0.7} {H - y - 0.7} 1.4 1.4 re S"


def pads_ops() -> list[str]:
    s = 6
    return [
        "0.5 w",
        # A1 ---[R1 82KOhm]---+---||--- GND: reference and value stand on R1's pin lines; the net is named like a part
        _pads_end(30, 100), _pads_wire(30, 100, 90, 100), _text(40, 99, s, "A1"),
        _line(90, 100, 104, 100), _rect(104, 97, 120, 103), _line(120, 100, 134, 100),
        _text(94, 99, s, "R1"), _text(120, 99, s, "82KOhm"),
        _pads_wire(134, 100, 180, 100), _dot(160, 100, 1.4),
        # C1 between its reference (above) and its value (below): each plate's ends lie in the two texts' boxes
        _line(180, 100, 186, 100), _line(186, 96, 186, 104), _line(189, 96, 189, 104), _line(189, 100, 195, 100),
        _text(184, 94.5, s, "C1"), _text(182, 110, s, "10nF"),
        _pads_wire(195, 100, 215, 100),
        f"{215} {H - 96} m {215} {H - 104} l {219} {H - 100} l h S", _text(221, 102, s, "GND"),
        # an amplifier drawn line by line, its supply a bare bar
        _pads_wire(160, 100, 160, 150), _pads_wire(160, 150, 240, 150), _line(240, 150, 254, 150),
        _line(254, 140, 254, 176), _line(254, 140, 284, 158), _line(254, 176, 284, 158),
        _line(240, 166, 254, 166), _line(284, 158, 298, 158),
        _text(244, 149, s, "3"), _text(244, 165, s, "2"), _text(289, 157, s, "1"),
        _text(272, 142, s, "U1"), _text(272, 180, s, "OPA838"),
        _pads_wire(240, 166, 230, 166), _pads_wire(230, 166, 230, 200), _line(226, 200, 230, 200),
        _text(222, 208, s, "+4V0"),
        _pads_wire(298, 158, 340, 158), _pads_end(340, 158), _text(320, 157, s, "OUT"),
    ]


def assembly_ops(title: str = "Assembly Top") -> list[str]:
    turned = f"0.866 0.5 -0.5 0.866 200 {H - 160} Tm"
    return ["0.5 w", _rect(60, 60, 300, 240), _text(140, 40, 10, title),
            _rect(90, 90, 110, 100), _text(94, 98, 6, "R1"), _rect(130, 90, 150, 100), _text(134, 98, 6, "C1"),
            _rect(180, 140, 240, 180), f"BT /F1 9 Tf {turned} (U1) Tj ET", _text(100, 200, 5, "1")]


@needs_mutool
def test_pads_drawing(tmp_path):
    result = scan(_pdf(tmp_path / "sch.pdf", pads_ops()))
    assert {r: c.value for r, c in result.netlist.components.items()} == \
        {"R1": "82KOhm", "C1": "10nF", "U1": "OPA838"}
    nets = _nets(result.netlist)
    assert nets[frozenset({"R1.1"})] == "A1"                    # a net label, not a part A1
    assert nets[frozenset({"C1.2"})] == "GND"
    assert nets[frozenset({"U1.2"})] == "+4V0"                  # a supply drawn as a bar
    assert nets[frozenset({"U1.1"})] == "OUT"
    assert frozenset({"R1.2", "C1.1", "U1.3"}) in nets
    assert len(nets) == 5


@needs_mutool
def test_assembly_drawing_places_the_schematic_parts(tmp_path):
    pytest.importorskip("pdfplumber")
    schematic = _pdf(tmp_path / "sch.pdf", pads_ops())
    drawing = _pdf(tmp_path / "asm.pdf", assembly_ops())
    result, files = scan_to_files([schematic, drawing], tmp_path / "out")
    assert len(result.pages) == 1 and len(result.assembly) == 1     # the drawing is not read for nets
    assert len(result.netlist.nets) == 5
    placed = result.placement()
    assert set(placed) == {"R1", "C1", "U1"}                        # U1 is written at an angle
    assert {p["side"] for p in placed.values()} == {"top"}
    assert placed["R1"]["x"] == pytest.approx(97.5, abs=3) and placed["R1"]["y"] == pytest.approx(96, abs=3)
    assert result.assembly[0].image.exists()
    assert "placement" in files["report"].read_text(encoding="utf-8")


def shunt_ops() -> list[str]:
    """A shunt regulator: cathode and reference are on one net and their lines end 3 points apart. NC4 is a pin left open."""
    s = 6
    return ["0.5 w", _line(100, 60, 100, 97), f"{97} {H - 103} m {103} {H - 103} l {100} {H - 97} l h S", _line(97, 97, 103, 97),
            _line(100, 103, 100, 140), _line(70, 100, 98.5, 100), _line(70, 60, 70, 100), _line(40, 60, 100, 60), _dot(70, 60),
            _text(42, 59, s, "VREF"), _text(108, 96, s, "U6"), _text(108, 104, s, "TL431"), _text(80, 106, 2, "NC4"),
            f"{96} {H - 140} m {104} {H - 140} l {100} {H - 144} l h S", _text(94, 152, s, "GND")]


@needs_mutool
def test_two_pins_close_together_on_one_net(tmp_path):
    netlist = scan(_pdf(tmp_path / "shunt.pdf", shunt_ops())).netlist
    pins = {net.name: sorted(node.pin for node in net.nodes if node.ref == "U6") for net in netlist.nets}
    assert pins == {"VREF": ["1", "3"], "GND": ["2"]} or pins == {"VREF": ["1", "2"], "GND": ["3"]}


@needs_mutool
def test_assembly_drawing_alone_and_bottom_side(tmp_path):
    pytest.importorskip("pdfplumber")
    result = scan(_pdf(tmp_path / "asm.pdf", assembly_ops("Assembly Bottom")))
    assert set(result.netlist.components) == {"R1", "C1", "U1"} and not result.netlist.nets
    assert {p["side"] for p in result.placement().values()} == {"bottom"}
    assert any("together with the schematic" in n for n in result.report.notes)


def test_mspm0_board_with_an_unnamed_led():
    """A scanned netlist has no pin names on an LED: the circuit tells anode from cathode."""
    from embeddyn.mechatronics.importer.analysis import Resolver, load_library
    netlist = Netlist(source=Path("x"))
    for ref, value in (("U5", "MSPM0C1103SRUK"), ("D1", "VLMS1500-GS08"), ("R31", "10KOhm")):
        netlist.components[ref] = Component(ref=ref, value=value)
    netlist.nets = [Net("GND", [Node("D1", "1", ""), Node("U5", "5", "VSS")]),
                    Net("N1", [Node("D1", "2", ""), Node("R31", "1", "")]),
                    Net("N2", [Node("R31", "2", ""), Node("U5", "1", "PA28/A5")])]
    plan = Resolver(netlist, None, load_library()).resolve()
    assert plan.platform.endswith("mspm0c1103.repl")
    led, = plan.leds
    assert (led.color, led.pin.name, led.pin.gpio, led.pin.number, led.active_low, led.series_ohm) == \
        ("red", "PA28", "iomux", 28, False, 10000)
