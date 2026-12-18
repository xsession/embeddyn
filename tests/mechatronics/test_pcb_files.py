"""Board manufacturing files to a netlist: Gerber (RS-274X, X2), Excellon, pick-and-place, IPC-D-356, assembly PDF.

The tests write a small two-layer board (30 x 20 mm) whose answer is known:

    J1 (1x3 header, TH, pin 1 square)  R1 (0603)  C1 (0603, turned 90°)  U1 (SOIC-8, pads from an aperture macro)

    VCC: J1.1 R1.1 U1.8      (top traces, one with an arc)
    SIG: R1.2 U1.1           (top; a stub towards OUT cut away by clear polarity)
    OUT: C1.2 U1.2
    GND: C1.1 U1.4 J1.3      (top trace, a copper region, a via, a bottom trace)
    EN:  U1.5 J1.2           (top, a via, bottom)

in millimetres with leading-zero omission and X2 attributes (KiCad style), in inches with trailing-zero omission
and no attributes, with drill files in both conventions, a KiCad .pos and a JLC CPL file, an IPC-D-356 netlist and
assembly PDFs (text with a BOM table, and a scanned page).
"""
from __future__ import annotations

import base64
import json
import math
import shutil
import subprocess
import threading
import urllib.request
import zipfile
from pathlib import Path

import pytest

from embeddyn.mechatronics.importer.pcb_files import normalise_package, read_files, write_all
from embeddyn.mechatronics.importer.pcb_files import excellon, gerber
from embeddyn.mechatronics.importer.pcb_files.inputs import identify, unzip
from embeddyn.mechatronics.importer.pcb_files.placement import expand_designators, read_ipc356, read_placement

# --- the board ------------------------------------------------------------------------------------------------

U1 = (18.0, 11.0)
SOIC = [(-2.475, 1.905), (-2.475, 0.635), (-2.475, -0.635), (-2.475, -1.905),
        (2.475, -1.905), (2.475, -0.635), (2.475, 0.635), (2.475, 1.905)]          # pins 1..8, IPC zero orientation
U1_PINS = {str(k + 1): (U1[0] + dx, U1[1] + dy) for k, (dx, dy) in enumerate(SOIC)}
PADS = {  # (ref, pin): (x, y, aperture, net, pin name)
    ("R1", "1"): (7.2, 14.0, "R0603", "VCC", ""), ("R1", "2"): (8.8, 14.0, "R0603", "SIG", ""),
    ("C1", "1"): (8.0, 7.2, "R0603V", "GND", ""), ("C1", "2"): (8.0, 8.8, "R0603V", "OUT", ""),
    ("J1", "1"): (26.0, 6.0, "SQ", "VCC", ""), ("J1", "2"): (26.0, 8.54, "TH", "EN", ""),
    ("J1", "3"): (26.0, 11.08, "TH", "GND", ""),
}
U1_NETS = {"1": "SIG", "2": "OUT", "3": "", "4": "GND", "5": "EN", "6": "", "7": "", "8": "VCC"}
U1_NAMES = {"1": "OUT1", "2": "IN1-", "3": "IN1+", "4": "V-", "5": "IN2+", "6": "IN2-", "7": "OUT2", "8": "V+"}
for _pin, (_x, _y) in U1_PINS.items():
    PADS[("U1", _pin)] = (_x, _y, "SOIC", U1_NETS[_pin], U1_NAMES[_pin])
VIAS = [(12.0, 4.0, "GND"), (21.5, 7.5, "EN")]
TOP_TRACES = [  # (net, points, arc) - arc: (index of the arc's end point, centre)
    ("VCC", [(26.0, 6.0), (23.0, 6.0), (23.0, 12.905), (20.475, 12.905)], None),
    ("VCC", [(7.2, 14.0), (7.2, 16.0), (8.2, 17.0), (22.0, 17.0), (22.0, 12.905)], (2, (8.2, 16.0))),
    ("SIG", [(8.8, 14.0), (12.0, 14.0), (12.0, 12.905), (15.525, 12.905)], None),
    ("OUT", [(8.0, 8.8), (10.0, 8.8), (10.0, 11.635), (15.525, 11.635)], None),
    ("GND", [(8.0, 7.2), (8.0, 4.0), (12.0, 4.0), (15.525, 4.0)], None),
    ("EN", [(20.475, 9.095), (21.5, 9.095), (21.5, 7.5)], None),
    ("", [(13.0, 12.905), (13.0, 11.635)], None),           # a stub across SIG and OUT: cut by clear polarity
]
BOTTOM_TRACES = [
    ("GND", [(12.0, 4.0), (28.0, 4.0), (28.0, 11.08), (26.0, 11.08)]),
    ("EN", [(21.5, 7.5), (26.0, 7.5), (26.0, 8.54)]),
]
GND_REGION = [(15.2, 3.7), (15.85, 3.7), (15.85, 9.2), (15.2, 9.2)]
NETS = {"VCC": {"J1.1", "R1.1", "U1.8"}, "SIG": {"R1.2", "U1.1"}, "OUT": {"C1.2", "U1.2"},
        "GND": {"C1.1", "U1.4", "J1.3"}, "EN": {"U1.5", "J1.2"}}
PARTS = {"R1": ("10k", "R_0603_1608Metric", 8.0, 14.0, 0.0), "C1": ("100n", "C_0603_1608Metric", 8.0, 8.0, 90.0),
         "U1": ("LM358", "SOIC-8_3.9x4.9mm_P1.27mm", 18.0, 11.0, 0.0),
         "J1": ("Conn_01x03", "PinHeader_1x03_P2.54mm_Vertical", 26.0, 6.0, 90.0)}


class _Fmt:
    def __init__(self, inch: bool, trailing: bool):
        self.inch, self.trailing = inch, trailing
        self.int_digits, self.dec_digits = (2, 4) if inch else (4, 6)

    def header(self) -> str:
        z = "T" if self.trailing else "L"
        d = f"{self.int_digits}{self.dec_digits}"
        return f"%FS{z}AX{d}Y{d}*%\n%MO{'IN' if self.inch else 'MM'}*%\n"

    def u(self, mm: float) -> float:                     # a size in file units
        return mm / 25.4 if self.inch else mm

    def c(self, mm: float) -> str:
        v = int(round(self.u(mm) * 10 ** self.dec_digits))
        sign = "-" if v < 0 else ""
        digits = str(abs(v))
        if self.trailing:
            digits = digits.rjust(self.int_digits + self.dec_digits, "0").rstrip("0") or "0"
        return sign + digits

    def xy(self, x: float, y: float) -> str:
        return f"X{self.c(x)}Y{self.c(y)}"


def _apertures(f: _Fmt, x2: bool) -> str:
    u = f.u
    a = ["%AMRoundRect*\n0 rounded rectangle: $1 width, $2 height, $3 corner radius*\n$4=$1/2-$3*\n$5=$2/2-$3*\n"
         "21,1,$1,$2-2x$3,0,0,0*\n21,1,$1-2x$3,$2,0,0,0*\n1,1,2x$3,$4,$5*\n1,1,2x$3,-$4,$5*\n1,1,2x$3,$4,-$5*\n"
         "1,1,2x$3,-$4,-$5*%\n"]

    def ta(fn):
        return f"%TA.AperFunction,{fn}*%\n" if x2 else ""
    a.append(ta("SMDPad,CuDef") + f"%ADD10R,{u(0.9):.5f}X{u(0.95):.5f}*%\n%ADD11R,{u(0.95):.5f}X{u(0.9):.5f}*%\n"
             f"%ADD12RoundRect,{u(1.5):.5f}X{u(0.6):.5f}X{u(0.15):.5f}*%\n")
    a.append(ta("ComponentPad") + f"%ADD13R,{u(1.7):.5f}X{u(1.7):.5f}*%\n%ADD14C,{u(1.7):.5f}*%\n")
    a.append(ta("ViaPad") + f"%ADD15C,{u(0.6):.5f}*%\n")
    a.append(ta("Conductor") + f"%ADD16C,{u(0.25):.5f}*%\n")
    a.append(ta("Profile") + f"%ADD17C,{u(0.1):.5f}*%\n")
    a.append((("%TD*%\n") if x2 else "") + f"%ADD18R,{u(0.6):.5f}X{u(0.6):.5f}*%\n")
    return "".join(a)


APERTURE = {"R0603": 10, "R0603V": 11, "SOIC": 12, "SQ": 13, "TH": 14}


def _gerber(f: _Fmt, function: str | None, body: str, x2: bool) -> str:
    head = "G04 test board*\n"
    if function and x2:
        head += f"%TF.GenerationSoftware,test,pcbfiles,1*%\n%TF.FileFunction,{function}*%\n"
    elif function:
        head += f"G04 layer {function}*\n"
    return head + f.header() + _apertures(f, x2) + "G01*\n%LPD*%\n" + body + "M02*\n"


def _copper(f: _Fmt, side: str, x2: bool) -> str:
    out = []

    def attrs(obj: dict) -> str:
        if not x2:
            return ""
        return "".join(f"%TO.{k},{','.join(v)}*%\n" for k, v in obj.items())
    for (ref, pin), (x, y, ap, net, name) in PADS.items():
        if side == "bottom" and ap not in ("SQ", "TH"):
            continue
        p = [ref, pin] + ([name] if name else [])
        out.append(attrs({"P": p, "N": [net or f"unconnected-({ref}-Pad{pin})"]}))
        out.append(f"D{APERTURE[ap]}*\n{f.xy(x, y)}D03*\n" + ("%TD*%\n" if x2 else ""))
    for x, y, net in VIAS:
        out.append(attrs({"N": [net]}) + f"D15*\n{f.xy(x, y)}D03*\n" + ("%TD*%\n" if x2 else ""))
    traces = [(n, pts, arc) for n, pts, arc in TOP_TRACES] if side == "top" else \
        [(n, pts, None) for n, pts in BOTTOM_TRACES]
    out.append("D16*\n")
    for net, pts, arc in traces:
        if net:
            out.append(attrs({"N": [net]}))
        out.append(f"{f.xy(*pts[0])}D02*\n")
        for k, (x, y) in enumerate(pts[1:], 1):
            if arc and k == arc[0]:
                cx, cy = arc[1]
                px, py = pts[k - 1]
                out.append(f"G75*\nG02{f.xy(x, y)}I{f.c(cx - px)}J{f.c(cy - py)}D01*\nG01*\n")
            else:
                out.append(f"{f.xy(x, y)}D01*\n")
        if net and x2:
            out.append("%TD*%\n")
    if side == "top":
        out.append(attrs({"N": ["GND"]}) + "G36*\n" + f"{f.xy(*GND_REGION[0])}D02*\n" +
                   "".join(f"{f.xy(x, y)}D01*\n" for x, y in GND_REGION[1:] + GND_REGION[:1]) + "G37*\n" +
                   ("%TD*%\n" if x2 else ""))
        out.append(f"%LPC*%\nD18*\n{f.xy(13.0, 12.27)}D03*\n%LPD*%\n")
    return "".join(out)


def _mask_or_paste(f: _Fmt, side: str, paste: bool) -> str:
    out = []
    for (ref, pin), (x, y, ap, _, _) in PADS.items():
        th = ap in ("SQ", "TH")
        if (paste and th) or (side == "bottom" and not th):
            continue
        out.append(f"D{APERTURE[ap]}*\n{f.xy(x, y)}D03*\n")
    return "".join(out)


def _outline(f: _Fmt) -> str:
    pts = [(0, 0), (30, 0), (30, 20), (0, 20), (0, 0)]
    return "D17*\n" + f"{f.xy(*pts[0])}D02*\n" + "".join(f"{f.xy(x, y)}D01*\n" for x, y in pts[1:])


def _drill_mm() -> tuple[str, str]:
    pth = ("M48\n; DRILL file {test} \n; FORMAT={-:-/ absolute / metric / decimal}\n"
           "; #@! TF.FileFunction,Plated,1,2,PTH\nFMAT,2\nMETRIC\n; #@! TA.AperFunction,Plated,PTH,ViaDrill\n"
           "T1C0.300\n; #@! TA.AperFunction,Plated,PTH,ComponentDrill\nT2C1.000\n%\nG90\nG05\nT1\n" +
           "".join(f"X{x}Y{y}\n" for x, y, _ in VIAS) + "T2\nX26.0Y6.0\nX26.0Y8.54\nX26.0Y11.08\nT0\nM30\n")
    npth = ("M48\n; #@! TF.FileFunction,NonPlated,1,2,NPTH\nMETRIC\nT1C3.000\nT2C1.000\n%\nG90\nG05\nT1\nX3.0Y3.0\n"
            "T2\nX2.0Y17.0G85X4.0Y17.0\nG00X2.0Y18.5\nM15\nG01X4.0Y18.5\nM16\nG05\nT0\nM30\n")
    return pth, npth


def _drill_inch_lz() -> str:
    def c(mm):
        v = int(round(mm / 25.4 * 10000))
        return str(v).rjust(6, "0").rstrip("0") or "0"           # leading zeros kept, trailing left out
    return ("M48\nINCH,LZ\nT01C0.0118\nT02C0.0394\n%\nT01\n" + "".join(f"X{c(x)}Y{c(y)}\n" for x, y, _ in VIAS) +
            "T02\n" + "".join(f"X{c(26.0)}Y{c(y)}\n" for y in (6.0, 8.54, 11.08)) + "M30\n")


def write_board(folder: Path, inch: bool = False, trailing: bool = False, x2: bool = True,
                names: str = "kicad") -> dict[str, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    f = _Fmt(inch, trailing)
    files = {}
    layers = [("F_Cu", ".gtl", "Copper,L1,Top", _copper(f, "top", x2)),
              ("B_Cu", ".gbl", "Copper,L2,Bot", _copper(f, "bottom", x2)),
              ("F_Mask", ".gts", "Soldermask,Top", _mask_or_paste(f, "top", False)),
              ("B_Mask", ".gbs", "Soldermask,Bot", _mask_or_paste(f, "bottom", False)),
              ("F_Paste", ".gtp", "Paste,Top", _mask_or_paste(f, "top", True)),
              ("Edge_Cuts", ".gko", "Profile,NP", _outline(f))]
    for kicad, protel, function, body in layers:
        name = f"board-{kicad}.gbr" if names == "kicad" else f"board{protel}"
        path = folder / name
        path.write_text(_gerber(f, function, body, x2))
        files[kicad] = path
    if inch:
        (folder / "board.txt").write_text(_drill_inch_lz())
        files["drill"] = folder / "board.txt"
    else:
        pth, npth = _drill_mm()
        (folder / "board-PTH.drl").write_text(pth)
        (folder / "board-NPTH.drl").write_text(npth)
        files["drill"] = folder / "board-PTH.drl"
    return files


def write_pos(path: Path) -> Path:
    lines = ["### Footprint positions - created by a test ###", "## Unit = mm, Angle = deg.", "## Side : top",
             "# Ref     Val        Package                          PosX       PosY       Rot  Side"]
    for ref, (val, pkg, x, y, rot) in sorted(PARTS.items()):
        lines.append(f"{ref:<9} {val:<10} {pkg:<32} {x:9.4f} {y:9.4f} {rot:9.4f}  top")
    lines.append("## End")
    path.write_text("\n".join(lines) + "\n")
    return path


def write_cpl(path: Path) -> Path:
    rows = ["Designator,Val,Package,Mid X,Mid Y,Rotation,Layer"]
    for ref, (val, pkg, x, y, rot) in sorted(PARTS.items()):
        rows.append(f'{ref},"{val}",{pkg},{x}mm,{y}mm,{rot},Top')
    path.write_text("\n".join(rows) + "\n")
    return path


def write_ipc(path: Path) -> Path:
    long_sig = "SIGNAL_FROM_RESISTOR"
    lines = ["C  IPC-D-356 test netlist", "P  JOB   test", "P  UNITS CUST 1", "P  DIM   N",
             f"P  NNAME1     {long_sig}"]

    def rec(code, net, ref, pin, x, y, w, h, drill=None, access=1):
        d = f"D{int(round(drill * 1000)):04d}P" if drill else "      "
        return (f"{code}{net:<14.14}   {ref:<6.6}-{pin:<4.4}M{d}A{access:02d}X{int(round(x * 1000)):+07d}"
                f"Y{int(round(y * 1000)):+07d}X{int(round(w * 1000)):04d}Y{int(round(h * 1000)):04d}R000 S0")
    for (ref, pin), (x, y, ap, net, _) in PADS.items():
        net = {"SIG": "NNAME1", "": "N/C"}.get(net, net)
        if ap in ("SQ", "TH"):
            lines.append(rec("317", net, ref, pin, x, y, 1.7, 1.7, 1.0, 0))
        else:
            w, h = {"R0603": (0.9, 0.95), "R0603V": (0.95, 0.9), "SOIC": (1.5, 0.6)}[ap]
            lines.append(rec("327", net, ref, pin, x, y, w, h))
    for x, y, net in VIAS:
        lines.append(rec("317", net, "VIA", "", x, y, 0.6, 0.6, 0.3, 0))
    lines.append("999")
    path.write_text("\n".join(lines) + "\n")
    return path


# --- a vector PDF written by hand (no PDF library needed) -------------------------------------------------------

def write_pdf(path: Path, pages: list[str], width: int = 600, height: int = 400) -> Path:
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None,
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for content in pages:
        stream = content.encode("latin-1")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{content}\nendstream")
        content_id = len(objects)
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] "
                       f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>")
        kids.append(len(objects))
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>"
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for k, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{k} 0 obj\n{obj}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))
    return path


def _text(x: float, y: float, text: str, size: float = 6.0, centred: bool = False) -> str:
    if centred:                                    # Helvetica capitals and digits are about 0.6 em wide
        x -= 0.6 * size * len(text) / 2
        y -= 0.35 * size
    return f"BT /F1 {size} Tf {x:.2f} {y:.2f} Td ({text}) Tj ET"


def assembly_page(bom: bool = True) -> str:
    # the board drawn at 5 pt/mm, its lower left at (50, 150)
    ops = ["0.5 w 50 150 150 100 re S"]
    centres = {"R1": (8.0, 14.0), "C1": (8.0, 8.0), "U1": (18.0, 11.0), "J1": (26.0, 8.54)}
    for ref, (x, y) in centres.items():
        ops.append(_text(50 + 5 * x, 150 + 5 * y, ref, 5, centred=True))
    ops.append(_text(50, 120, "Assembly drawing, top side", 8))
    if bom:
        rows = [("Designator", "Value", "Footprint", "MPN"), ("R1", "10k", "0603", "RC0603FR-0710KL"),
                ("C1", "100n", "0603", "CL10B104KB8NNNC"), ("U1", "LM358", "SOIC-8", "LM358DR"),
                ("J1", "Header", "PinHeader_1x03", "PH1-03")]
        cols = [260, 320, 370, 450]
        for k, row in enumerate(rows):
            for x, cell in zip(cols, row):
                ops.append(_text(x, 350 - 12 * k, cell, 7))
    return "\n".join(ops)


# --- parsers ------------------------------------------------------------------------------------------------------

def test_gerber_parser_basics(tmp_path):
    files = write_board(tmp_path / "mm")
    layer = gerber.parse(files["F_Cu"])
    assert layer.units == "mm" and layer.function == ["Copper", "L1", "Top"]
    flashes = [o for o in layer.objects if isinstance(o, gerber.Flash)]
    u1 = [o for o in flashes if o.attrs.get(".P", [""])[0] == "U1"]
    assert len(u1) == 8 and u1[0].attrs[".P"] == ["U1", "1", "OUT1"]
    box = gerber.shapes_bbox(u1[0].shapes)                       # the rounded-rectangle macro: 1.5 x 0.6
    assert box[2] - box[0] == pytest.approx(1.5, abs=1e-6) and box[3] - box[1] == pytest.approx(0.6, abs=1e-6)
    assert (u1[0].x, u1[0].y) == pytest.approx(U1_PINS["1"])
    assert any(isinstance(o, gerber.Region) for o in layer.objects)
    assert any(not o.dark for o in layer.objects)                # the clear flash
    arc = next(o for o in layer.objects if isinstance(o, gerber.Draw) and len(o.points) > 4)
    for x, y in arc.points[1:-3]:                                 # on the quarter circle around (8.2, 16)
        assert math.hypot(x - 8.2, y - 16.0) == pytest.approx(1.0, abs=1e-6)
    inch = gerber.parse(write_board(tmp_path / "in", inch=True, trailing=True, x2=False)["F_Cu"])
    assert inch.units == "inch"
    inch_u1 = [o for o in inch.objects if isinstance(o, gerber.Flash) and abs(o.x - U1_PINS["1"][0]) < 0.01
               and abs(o.y - U1_PINS["1"][1]) < 0.01]
    assert inch_u1 and gerber.shapes_bbox(inch_u1[0].shapes)[2] - gerber.shapes_bbox(inch_u1[0].shapes)[0] == \
        pytest.approx(1.5, abs=1e-3)


def test_macro_primitives_and_step_repeat(tmp_path):
    text = ("%FSLAX36Y36*%\n%MOMM*%\n%AMTHERM*\n7,0,0,$1,$2,0.2,45*%\n%AMOUT*\n4,1,3,0,0,1,0,1,1,0,0,0*%\n"
            "%AMPOLY*\n5,1,6,0,0,2,0*%\n%AMVEC*\n20,1,0.2,0,0,2,0,0*\n22,1,1,1,3,3,0*%\n"
            "%ADD10THERM,2X1*%\n%ADD11OUT*%\n%ADD12POLY*%\n%ADD13VEC*%\n%ADD14O,2X1*%\n%ADD15P,1X6*%\n"
            "%SRX3Y2I5J4*%\nD11*\nX0Y0D03*\n%SR*%\nD10*\nX20000000Y0D03*\nD12*\nX30000000Y0D03*\nD13*\n"
            "X40000000Y0D03*\nD14*\nX50000000Y0D03*\nD15*\nX60000000Y0D03*\nG74*\nG03X1000000Y1000000I1000000J0D01*\n"
            "M02*\n")
    layer = gerber.parse(tmp_path / "t.gbr", text)
    flashes = [o for o in layer.objects if isinstance(o, gerber.Flash)]
    outs = [o for o in flashes if o.aperture.template == "OUT"]
    assert sorted((o.x, o.y) for o in outs) == [(0, 0), (0, 4), (5, 0), (5, 4), (10, 0), (10, 4)]
    therm = next(o for o in flashes if o.aperture.template == "THERM")
    assert therm.aperture.clear_inside and gerber.shapes_bbox(therm.shapes) == pytest.approx((19, -1, 21, 1), abs=1e-6)
    poly = next(o for o in flashes if o.aperture.template == "POLY")
    assert gerber.shapes_bbox(poly.shapes) == pytest.approx((29, -math.sqrt(3) / 2, 31, math.sqrt(3) / 2), abs=1e-6)
    vec = next(o for o in flashes if o.aperture.template == "VEC")
    assert gerber.shapes_bbox(vec.shapes) == pytest.approx((40, -0.1, 44, 4), abs=1e-6)
    assert gerber.evaluate("($1+2)x3-$2/2", {1: 1.0, 2: 4.0}) == pytest.approx(7.0)
    assert gerber.evaluate("-$1x-2", {1: 1.5}) == pytest.approx(3.0)


def test_excellon_variants(tmp_path):
    pth, npth = _drill_mm()
    d = excellon.parse(tmp_path / "board-PTH.drl", pth)
    vias = [h for h in d.holes if h.via]
    assert len(d.holes) == 5 and len(vias) == 2 and all(h.plated for h in d.holes)
    assert sorted((h.x, h.y) for h in vias) == [(12.0, 4.0), (21.5, 7.5)]
    n = excellon.parse(tmp_path / "board-NPTH.drl", npth)
    assert not any(h.plated for h in n.holes)
    slots = [h for h in n.holes if h.end]
    assert [(h.x, h.y, h.end) for h in slots] == [(2.0, 17.0, (4.0, 17.0)), (2.0, 18.5, (4.0, 18.5))]
    lz = excellon.parse(tmp_path / "board.txt", _drill_inch_lz())
    assert len(lz.holes) == 5
    j = sorted((round(h.x, 2), round(h.y, 2)) for h in lz.holes if h.diameter > 0.5)
    assert j == [(26.0, 6.0), (26.0, 8.54), (26.0, 11.08)]
    tz = excellon.parse(tmp_path / "tz.drl", "M48\nINCH,TZ\nT1C0.04\n%\nT1\nX1Y25000\nM30\n")
    assert (tz.holes[0].x, tz.holes[0].y) == pytest.approx((0.0001 * 25.4, 2.5 * 25.4))


def test_layer_names():
    cases = {"b-F_Cu.gbr": ("copper", "top"), "b-B_Cu.gbr": ("copper", "bottom"), "b-In2_Cu.gbr": ("copper", "inner"),
             "b-F_Mask.gbr": ("mask", "top"), "b-B_Paste.gbr": ("paste", "bottom"),
             "b-F_Silkscreen.gbr": ("silk", "top"), "b-Edge_Cuts.gbr": ("outline", ""), "b.GTL": ("copper", "top"),
             "b.GBO": ("silk", "bottom"), "b.G2": ("copper", "inner"), "b.GKO": ("outline", ""),
             "b.cmp": ("copper", "top"), "b.sol": ("copper", "bottom"), "b.stc": ("mask", "top"),
             "b.crs": ("paste", "bottom"), "b.plc": ("silk", "top")}
    for name, want in cases.items():
        info = identify(Path(name), [])
        assert (info.kind, info.side) == want, name
    assert identify(Path("x.gbr"), ["Copper", "L3", "Inr"]).order == 3
    assert identify(Path("x.gbr"), ["Soldermask", "Bot"]).kind == "mask"


def test_placement_and_ipc_files(tmp_path):
    rows, _ = read_placement(write_pos(tmp_path / "board-top.pos"))
    assert {r.ref: (r.value, r.x, r.y, r.rotation, r.side) for r in rows}["C1"] == ("100n", 8.0, 8.0, 90.0, "top")
    rows, _ = read_placement(write_cpl(tmp_path / "cpl.csv"))
    assert {r.ref: (r.package, r.x, r.y) for r in rows}["U1"] == ("SOIC-8_3.9x4.9mm_P1.27mm", 18.0, 11.0)
    alt = tmp_path / "Pick Place for board.txt"
    alt.write_text('Altium Designer Pick and Place Locations\nUnits used in the file = mil\n\n'
                   '"Designator","Comment","Layer","Footprint","Center-X(mil)","Center-Y(mil)","Rotation"\n'
                   '"R7","4k7","BottomLayer","0402","1000","500","180"\n')
    rows, _ = read_placement(alt)
    assert (rows[0].ref, rows[0].side, rows[0].x, rows[0].y) == ("R7", "bottom", pytest.approx(25.4),
                                                                 pytest.approx(12.7))
    points, _ = read_ipc356(write_ipc(tmp_path / "board.d356"))
    by = {(p.ref, p.pin): p for p in points}
    assert by[("R1", "2")].net == "SIGNAL_FROM_RESISTOR" and by[("J1", "1")].drill == pytest.approx(1.0)
    assert (by[("U1", "8")].x, by[("U1", "8")].y) == pytest.approx(U1_PINS["8"])
    assert sum(p.via for p in points) == 2
    assert expand_designators("R1, R3-R5 C2;C7..C8") == ["R1", "R3", "R4", "R5", "C2", "C7", "C8"]
    assert normalise_package("Resistor_SMD:R_0603_1608Metric") == "0603"
    assert normalise_package("SOIC-8_3.9x4.9mm_P1.27mm") == "SOIC-8"
    assert normalise_package("PinHeader_1x03_P2.54mm_Vertical") == "PinHeader_1x03_P2.54mm_Vertical"


# --- whole boards --------------------------------------------------------------------------------------------------

def _nets_by_members(result) -> dict[frozenset, str]:
    return {frozenset(f"{r}.{p}" for r, p in nodes): name for name, nodes in result.nets.items()}


def _check_nets(result, named: bool) -> None:
    got = _nets_by_members(result)
    for name, members in NETS.items():
        assert frozenset(members) in got, (name, sorted(got))
        if named:
            assert got[frozenset(members)] == ("SIGNAL_FROM_RESISTOR" if name == "SIG" and named == "ipc" else name)
    assert len([m for m in got if len(m) >= 2]) == len(NETS)


def test_x2_gerbers_give_exact_parts_pins_and_nets(tmp_path):
    folder = tmp_path / "fab"
    write_board(folder)
    write_pos(folder / "board-top.pos")
    result = read_files([folder], work=tmp_path / "work")
    assert result.net_source == "x2" and result.exact
    assert sorted(p.ref for p in result.parts) == ["C1", "J1", "R1", "U1"]
    _check_nets(result, named=True)
    u1 = result.part("U1")
    assert (u1.value, u1.package) == ("LM358", "SOIC-8")
    assert {p.pin: p.name for p in u1.pins}["4"] == "V-"
    assert not any(p.guessed for part in result.parts for p in part.pins)
    for (ref, pin), (x, y, *_r) in PADS.items():
        got = next(p for p in result.part(ref).pins if p.pin == pin)
        assert (got.x, got.y) == pytest.approx((x, y), abs=1e-6)
    j1 = result.part("J1")
    assert all(p.side == "both" and p.hole == pytest.approx(1.0) for p in j1.pins)
    assert len(result.vias) == 2
    assert not any("join" in n and "differently named" in n for n in result.notes), result.notes
    files = write_all(result, tmp_path / "out")
    from embeddyn.mechatronics.importer.kicad_netlist import read_netlist
    net = read_netlist(files["netlist"])
    assert {n.name for n in net.nets} >= set(NETS)
    assert net.components["R1"].value == "10k"
    report = json.loads(files["report"].read_text())
    assert report["exact_nets"] and report["board_mm"] == [30.0, 20.0]
    assert {"overlay_top", "overlay_bottom", "schematic"} <= set(files)


@pytest.mark.parametrize("variant", ["mm-kicad-pos", "inch-tz-protel-cpl"])
def test_copper_nets_and_rule_pins_from_placement(tmp_path, variant):
    folder = tmp_path / "fab"
    if variant == "mm-kicad-pos":
        write_board(folder, x2=False)
        write_pos(folder / "board-top.pos")
    else:
        write_board(folder, inch=True, trailing=True, x2=False, names="protel")
        write_cpl(folder / "board_cpl.csv")
    result = read_files([folder], work=tmp_path / "work")
    assert result.net_source == "copper"
    assert sorted(p.ref for p in result.parts) == ["C1", "J1", "R1", "U1"], result.notes
    _check_nets(result, named=False)
    assert len(result.vias) == 2
    assert {p.pin for p in result.part("U1").pins} == {str(k) for k in range(1, 9)}
    assert all(p.guessed for p in result.part("U1").pins)                     # numbered by rule
    assert not any(p.guessed for p in result.part("J1").pins)                 # square pad + one row
    assert result.part("C1").value == "100n" and result.part("C1").package == "0603"


def test_ipc356_gives_exact_nets(tmp_path):
    folder = tmp_path / "fab"
    files = write_board(folder, x2=False)
    ipc = write_ipc(tmp_path / "board.ipc")
    result = read_files([files[k] for k in ("F_Cu", "B_Cu", "Edge_Cuts")], drills=[files["drill"]], ipc=[ipc],
                        work=tmp_path / "work")
    assert result.net_source == "ipc"
    _check_nets(result, named="ipc")
    assert not any(p.guessed for part in result.parts for p in part.pins)
    # an IPC netlist on its own: the same nets, the pads from its records
    alone = read_files(ipc=[ipc], work=tmp_path / "work2")
    _check_nets(alone, named="ipc")


def test_unnamed_pad_groups_without_placement(tmp_path):
    folder = tmp_path / "fab"
    write_board(folder, x2=False)
    result = read_files([folder], work=tmp_path / "work")
    assert result.parts and all(p.ref.startswith("X") for p in result.parts)
    assert any("without a part" in n for n in result.notes)
    # the copper still joins the right pads: R1's two pads are one group, on two different nets
    assert len(result.nets) >= 4


def test_zip_input_and_unsafe_zip(tmp_path):
    folder = tmp_path / "fab"
    write_board(folder)
    archive = tmp_path / "fab.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for p in folder.iterdir():
            z.write(p, f"gerbers/{p.name}")
    result = read_files([archive], work=tmp_path / "work")
    assert result.net_source == "x2" and len(result.parts) == 4
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("../evil.gbr", "x")
    with pytest.raises(ValueError, match="unsafe"):
        unzip(bad, tmp_path / "unpacked")
    assert not (tmp_path / "evil.gbr").exists()


def test_assembly_pdf_with_gerbers(tmp_path):
    folder = tmp_path / "fab"
    write_board(folder, x2=False)
    pdf = write_pdf(tmp_path / "assembly.pdf", [assembly_page()])
    result = read_files([folder], pdfs=[pdf], work=tmp_path / "work")
    assert sorted(p.ref for p in result.parts) == ["C1", "J1", "R1", "U1"], result.notes
    values = {p.ref: (p.value, p.part_number) for p in result.parts}
    assert values["U1"] == ("LM358", "LM358DR") and values["R1"] == ("10k", "RC0603FR-0710KL")
    assert result.part("U1").x == pytest.approx(18.0, abs=0.5) and result.part("U1").y == pytest.approx(11.0, abs=0.5)
    assert len(result.part("U1").pins) == 8 and len(result.part("J1").pins) == 3
    by_refs = {frozenset(r for r, _ in nodes) for nodes in result.nets.values()}
    assert by_refs == {frozenset(n.split(".")[0] for n in m) for m in NETS.values()}
    files = write_all(result, tmp_path / "out")
    assert json.loads(files["report"].read_text())["bom"]["C1"]["value"] == "100n"


def test_assembly_pdf_alone_and_scanned(tmp_path):
    pdf = write_pdf(tmp_path / "assembly.pdf", [assembly_page()])
    result = read_files(pdfs=[pdf], work=tmp_path / "work")
    assert {p.ref: p.value for p in result.parts} == {"C1": "100n", "J1": "Header", "R1": "10k", "U1": "LM358"}
    assert not result.nets and any("no nets" in n for n in result.notes)
    u1 = result.part("U1")                                   # 1:1 from the page: 5 pt/mm drawn -> 1.764 mm/mm
    assert u1.x == pytest.approx(18.0 * 5 * 25.4 / 72, abs=0.6)
    write_all(result, tmp_path / "out")
    from PIL import Image
    scan = tmp_path / "scan.pdf"
    Image.new("RGB", (400, 300), "white").save(scan)
    raster = read_files(pdfs=[scan], work=tmp_path / "work2")
    assert not raster.parts and any("pictures only" in n for n in raster.notes)
    assert raster.assembly.pages[0].image is not None and raster.assembly.pages[0].image.exists()


def test_cli(tmp_path, capsys):
    from embeddyn.mechatronics.importer.pcb_files.__main__ import main
    folder = tmp_path / "fab"
    files = write_board(folder)
    pos = write_pos(tmp_path / "p.pos")
    assert main([str(files["F_Cu"]), str(files["B_Cu"]), str(files["Edge_Cuts"]), "--drill", str(files["drill"]),
                 "--pos", str(pos), "--out", str(tmp_path / "out")]) == 0
    out = capsys.readouterr().out
    assert "4 parts" in out and "5 nets (x2)" in out
    assert (tmp_path / "out" / "board.net").is_file() and (tmp_path / "out" / "overlay-top.png").is_file()


def test_lab_board_files(tmp_path):
    from embeddyn.mechatronics.gui.server import serve
    folder = tmp_path / "fab"
    write_board(folder, x2=False)
    pos = write_pos(tmp_path / "board-top.pos")
    archive = tmp_path / "fab.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for p in folder.iterdir():
            z.write(p, p.name)
    server = serve(None, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def post(path, body):
        request = urllib.request.Request(f"{base}/api/{path}", data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.loads(response.read())
    try:
        result = post("scan/files", {"root": str(tmp_path), "gerbers": "my fab.zip", "pos": str(pos),
                                     "uploads": [{"name": "my fab.zip",
                                                  "data": base64.b64encode(archive.read_bytes()).decode()}]})
        assert result["mode"] == "board-files" and result["out"].endswith("files-my_fab")
        assert [p["name"] for p in result["pages"]] == ["top", "bottom", "schematic"]
        assert sorted(p["ref"] for p in result["parts"]) == ["C1", "J1", "R1", "U1"]
        assert len(result["nets"]) == 5 and result["net_source"] == "copper"
        assert any(k.startswith("U1.") for k in result["guessed"])
        assert all(result["boxes"][r][0] == 1 for r in ("R1", "U1"))
        with urllib.request.urlopen(f"{base}/api/scan/image?path={result['pages'][0]['overlay']}", timeout=10) as r:
            assert r.read(4) == b"\x89PNG"
        # paths on this computer: a folder, and the PDF on its own page
        pdf = write_pdf(tmp_path / "assembly.pdf", [assembly_page()])
        again = post("scan/files", {"root": str(tmp_path), "gerbers": "fab", "pdf": "assembly.pdf",
                                    "out": "scans/fab2"})
        assert again["out"] == str(tmp_path / "scans" / "fab2")
        assert [p["name"] for p in again["pages"]][-1] == "assembly p1"
        assert {p["ref"]: p["value"] for p in again["parts"]}["U1"] == "LM358"
        imported = post("scan/import", {"out": result["out"], "title": "files board"})
        assert imported["mcu"] is None
        with pytest.raises(urllib.error.HTTPError):
            post("scan/files", {"root": str(tmp_path), "gerbers": "x.exe",
                                "uploads": [{"name": "x.exe", "data": base64.b64encode(b"MZ").decode()}]})
        del pdf
    finally:
        server.shutdown()
        server.server_close()


def _kicad_board() -> Path | None:
    root = Path(__file__).resolve().parents[2]
    for folder in ("examples", "tests"):
        for path in sorted((root / folder).rglob("*.kicad_pcb")):
            return path
    return None


@pytest.mark.skipif(shutil.which("kicad-cli") is None, reason="kicad-cli is not installed")
def test_kicad_exported_files_match_its_netlist(tmp_path):
    board = _kicad_board()
    if board is None:
        pytest.skip("no KiCad board in the repository")
    out = tmp_path / "fab"
    out.mkdir()
    subprocess.run(["kicad-cli", "pcb", "export", "gerbers", "--output", str(out) + "/", str(board)], check=True)
    subprocess.run(["kicad-cli", "pcb", "export", "drill", "--output", str(out) + "/", str(board)], check=True)
    subprocess.run(["kicad-cli", "pcb", "export", "pos", "--output", str(out / "board.pos"), str(board)], check=True)
    result = read_files([out], work=tmp_path / "work")
    sch = board.with_suffix(".kicad_sch")
    if not sch.exists():
        pytest.skip("the board has no schematic to compare with")
    from embeddyn.mechatronics.importer.kicad_netlist import export_netlist, read_netlist
    reference = read_netlist(export_netlist(sch, tmp_path / "ref.net"))
    want = {frozenset(f"{n.ref}.{n.pin}" for n in net.nodes) for net in reference.nets if len(net.nodes) >= 2}
    got = {frozenset(f"{r}.{p}" for r, p in nodes) for nodes in result.nets.values() if len(nodes) >= 2}
    assert want == got
