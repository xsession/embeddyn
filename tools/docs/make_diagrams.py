#!/usr/bin/env python3
"""The first version of the diagrams in docs/diagrams/*.drawio.svg.

Each file is a picture (SVG) and its draw.io source in one: open it in draw.io (app.diagrams.net, the desktop program
or the VS Code extension), change it and save; the pages show the saved file. This script only writes a diagram that
does not exist yet, so that a diagram changed by hand is kept (``--force`` writes all of them again).

    python tools/docs/make_diagrams.py [--force] [name ...]
"""
from __future__ import annotations

import argparse
import html
import math
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "docs" / "diagrams"
#: kind → (fill, stroke, text)
KIND = {
    "plain": ("#f4f1ea", "#8a8170", "#1f1d1a"),
    "accent": ("#ffd479", "#b07a00", "#1f1d1a"),
    "firmware": ("#cfe3ff", "#3b6fb6", "#10233f"),
    "electrical": ("#ffe0b8", "#c2741a", "#3d2405"),
    "mechanical": ("#d5f0d0", "#3f8f3a", "#12300f"),
    "analysis": ("#e8d9ff", "#7a4fc0", "#2a1650"),
    "money": ("#d9f2ea", "#1f8a70", "#0b2f27"),
    "free": ("#eef3f7", "#6b7f90", "#1c2730"),
    "group": ("none", "#9aa3ad", "#7d8590"),
}
LINE = "#7d8590"
FONT = "Inter, Helvetica, Arial, sans-serif"


class Diagram:
    def __init__(self, name: str, title: str):
        self.name, self.title = name, title
        self.nodes: dict[str, tuple] = {}
        self.edges: list[tuple] = []

    def box(self, key: str, label: str, x: int, y: int, w: int = 150, h: int = 54, kind: str = "plain") -> "Diagram":
        self.nodes[key] = (label, x, y, w, h, kind)
        return self

    def group(self, key: str, label: str, x: int, y: int, w: int, h: int) -> "Diagram":
        return self.box(key, label, x, y, w, h, "group")

    def link(self, a: str, b: str, label: str = "", dashed: bool = False, both: bool = False) -> "Diagram":
        self.edges.append((a, b, label, dashed, both))
        return self

    # --- draw.io -----------------------------------------------------------------------------------------------
    def mxfile(self) -> str:
        cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
        for key, (label, x, y, w, h, kind) in self.nodes.items():
            fill, stroke, text = KIND[kind]
            if kind == "group":
                style = f"rounded=1;arcSize=4;whiteSpace=wrap;html=1;fillColor=none;dashed=1;strokeColor={stroke};fontColor={text};verticalAlign=top;fontSize=12;fontStyle=1;"
            else:
                style = f"rounded=1;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};fontColor={text};fontSize=12;"
            value = html.escape(label.replace("\n", "<br>"), quote=True)
            cells.append(f'<mxCell id="{key}" value="{value}" style="{style}" vertex="1" parent="1"><mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
        for i, (a, b, label, dashed, both) in enumerate(self.edges):
            style = f"endArrow=block;html=1;rounded=0;strokeColor={LINE};fontColor={LINE};fontSize=11;" + ("dashed=1;" if dashed else "") + ("startArrow=block;" if both else "")
            cells.append(f'<mxCell id="e{i}" value="{html.escape(label, quote=True)}" style="{style}" edge="1" parent="1" source="{a}" target="{b}"><mxGeometry relative="1" as="geometry"/></mxCell>')
        w, h = self.size()
        return (f'<mxfile host="embeddyn" agent="tools/docs/make_diagrams.py"><diagram name="{html.escape(self.title, quote=True)}" id="{self.name}">'
                f'<mxGraphModel dx="{w}" dy="{h}" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="0" pageScale="1" math="0" shadow="0">'
                f'<root>{"".join(cells)}</root></mxGraphModel></diagram></mxfile>')

    # --- the picture -------------------------------------------------------------------------------------------
    def size(self) -> tuple[int, int]:
        return (max(x + w for _, x, _, w, _, _ in self.nodes.values()) + 12, max(y + h for _, _, y, _, h, _ in self.nodes.values()) + 12)

    @staticmethod
    def _edge_point(node: tuple, towards: tuple[float, float]) -> tuple[float, float]:
        """Where the line from the middle of a box to a point leaves the box."""
        _, x, y, w, h, _ = node
        cx, cy = x + w / 2, y + h / 2
        dx, dy = towards[0] - cx, towards[1] - cy
        if dx == 0 and dy == 0:
            return cx, cy
        scale = min((w / 2) / abs(dx) if dx else 1e9, (h / 2) / abs(dy) if dy else 1e9)
        return cx + dx * scale, cy + dy * scale

    @staticmethod
    def _head(tx: float, ty: float, fx: float, fy: float, size: float = 9.0) -> str:
        """An arrow head at (tx, ty) of a line that comes from (fx, fy)."""
        length = math.hypot(tx - fx, ty - fy) or 1.0
        ux, uy = (tx - fx) / length, (ty - fy) / length
        bx, by = tx - ux * size, ty - uy * size
        points = [(tx, ty), (bx - uy * size * 0.42, by + ux * size * 0.42), (bx + uy * size * 0.42, by - ux * size * 0.42)]
        return '<polygon points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in points) + f'" fill="{LINE}"/>'

    def svg(self) -> str:
        w, h = self.size()
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" version="1.1" width="{w}px" height="{h}px" viewBox="-6 -6 {w} {h}" '
               f'content="{html.escape(self.mxfile(), quote=True)}" role="img" aria-label="{html.escape(self.title, quote=True)}">',
               f'<title>{html.escape(self.title)}</title>']
        for label, x, y, bw, bh, kind in sorted(self.nodes.values(), key=lambda n: n[5] != "group"):
            fill, stroke, text = KIND[kind]
            dash = ' stroke-dasharray="6 4"' if kind == "group" else ""
            out.append(f'<rect x="{x}" y="{y}" width="{bw}" height="{bh}" rx="{6 if kind == "group" else 8}" fill="{fill}" stroke="{stroke}" stroke-width="1.3"{dash}/>')
            lines = label.split("\n")
            if kind == "group":
                out.append(f'<text x="{x + bw / 2}" y="{y + 17}" text-anchor="middle" font-family="{FONT}" font-size="12" font-weight="bold" fill="{text}">{html.escape(lines[0])}</text>')
                continue
            top = y + bh / 2 - (len(lines) - 1) * 7.5 + 4
            for i, line in enumerate(lines):
                weight = ' font-weight="bold"' if i == 0 and len(lines) > 1 else ""
                size = 12 if i == 0 else 11
                out.append(f'<text x="{x + bw / 2}" y="{top + i * 15}" text-anchor="middle" font-family="{FONT}" font-size="{size}"{weight} fill="{text}">{html.escape(line)}</text>')
        for a, b, label, dashed, both in self.edges:
            na, nb = self.nodes[a], self.nodes[b]
            ca, cb = (na[1] + na[3] / 2, na[2] + na[4] / 2), (nb[1] + nb[3] / 2, nb[2] + nb[4] / 2)
            (x1, y1), (x2, y2) = self._edge_point(na, cb), self._edge_point(nb, ca)
            dash = ' stroke-dasharray="5 4"' if dashed else ""
            out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{LINE}" stroke-width="1.4"{dash}/>')
            for (tx, ty), (fx, fy) in (((x2, y2), (x1, y1)), *((((x1, y1), (x2, y2)),) if both else ())):
                out.append(self._head(tx, ty, fx, fy))
            if label:
                mx, my = (x1 + x2) / 2, (y1 + y2) / 2
                wide = 6.2 * len(label) + 8
                out.append(f'<rect x="{mx - wide / 2:.1f}" y="{my - 9:.1f}" width="{wide:.1f}" height="17" rx="3" fill="#ffffff" fill-opacity="0.85"/>')
                out.append(f'<text x="{mx:.1f}" y="{my + 3.5:.1f}" text-anchor="middle" font-family="{FONT}" font-size="11" fill="#4d5560">{html.escape(label)}</text>')
        return "\n".join([*out, "</svg>"]) + "\n"


def diagrams() -> list[Diagram]:
    out = []

    d = Diagram("overview", "embeddyn: one project, every domain in step")
    d.box("proj", "project.yaml\nsignals · couplings · instances", 0, 150, 190, 60, "accent")
    d.box("master", "Co-simulation master\nfixed step · deterministic", 250, 150, 190, 60, "accent")
    d.box("fw", "Renode\nyour firmware.elf", 510, 0, 170, 54, "firmware")
    d.box("el", "ngspice\nthe circuit", 510, 84, 170, 54, "electrical")
    d.box("me", "MuJoCo · Webots\nthe mechanism", 510, 168, 170, 54, "mechanical")
    d.box("py", "Python plants · FMUs\neverything else", 510, 252, 170, 54, "plain")
    d.box("out", "Run\nCSV · telemetry · manifest", 250, 290, 190, 54, "plain")
    d.box("an", "Analysis\nmetrics · tune · tolerance\nestimate · verify · faults", 250, 390, 190, 66, "analysis")
    d.box("lab", "The Lab\n27 tabs in the browser", 0, 290, 190, 54, "plain")
    d.box("bench", "Test bench\nthe real board", 0, 396, 190, 54, "money")
    d.link("proj", "master")
    for k in ("fw", "el", "me", "py"):
        d.link("master", k, both=True)
    d.link("master", "out").link("out", "an").link("lab", "proj", "edits").link("out", "lab", "shows")
    d.link("bench", "an", "measured runs")
    out.append(d)

    d = Diagram("learning-path", "The learning path: four stages")
    d.group("s1", "Stage 1 · Foundations — nothing to install", 0, 0, 760, 100)
    d.box("first", "Your first\nsimulation", 16, 32, 130, 54, "accent")
    d.box("t1", "1 · DC motor\nspeed loop", 170, 32, 130, 54)
    d.box("t6", "6 · Instances\nand FMUs", 324, 32, 130, 54)
    d.box("t11", "11 · The Lab", 478, 32, 130, 54)
    d.box("con", "Core concepts", 622, 32, 124, 54)
    d.group("s2", "Stage 2 · Real simulators", 0, 130, 760, 100)
    d.box("t2", "2 · ngspice\nbridge", 16, 162, 130, 54, "electrical")
    d.box("t3", "3 · MuJoCo\narm", 170, 162, 130, 54, "mechanical")
    d.box("t4", "4 · Firmware in the\nloop: RC servo", 324, 162, 150, 54, "firmware")
    d.box("t5", "5 · Arm joint with\nSPI and I²C sensors", 498, 162, 160, 54, "firmware")
    d.group("s3", "Stage 3 · Engineering with runs", 0, 260, 760, 100)
    d.box("t7", "7 · Tuning", 16, 292, 130, 54, "analysis")
    d.box("t8", "8 · Tolerances\nand yield", 170, 292, 130, 54, "analysis")
    d.box("t9", "9 · Estimation\nfrom a bench test", 324, 292, 140, 54, "analysis")
    d.box("t10", "10 · Verifying\na model", 488, 292, 130, 54, "analysis")
    d.group("s4", "Stage 4 · Your own hardware", 0, 390, 760, 100)
    d.box("t12", "12 · A new MCU\nin the Lab", 16, 422, 130, 54, "money")
    d.box("t13", "13 · From pinout\nto debugger", 170, 422, 130, 54, "money")
    d.box("t14", "14 · An RF filter", 324, 422, 130, 54, "money")
    d.box("guides", "How-to guides\nyour board, your product", 498, 422, 180, 54)
    d.link("first", "t1").link("t1", "t6").link("t6", "t11").link("t4", "t5").link("t7", "t8").link("t12", "t13")
    d.link("s1", "s2").link("s2", "s3").link("s3", "s4")
    out.append(d)

    d = Diagram("lab-tabs", "The Lab's 27 tabs, by the job they do")
    d.box("design", "Design\nschematic · breadboard · 3-D\ninstruments · runs", 300, 235, 200, 70, "accent")
    d.group("g1", "Describe the hardware", 0, 0, 250, 206)
    for i, (k, t) in enumerate((("catalog", "Catalog"), ("builder", "Builder"), ("pins", "Pins"), ("harness", "Harness"))):
        d.box(k, t, 14 + (i % 2) * 116, 30 + (i // 2) * 56, 106, 44)
    d.group("g2", "Design the parts of the product", 275, 0, 250, 206)
    for i, (k, t) in enumerate((("hdl", "HDL"), ("mechanical", "Mechanical"), ("fan", "Fan"), ("states", "States"), ("uidesign", "UI"))):
        d.box(k, t, 289 + (i % 2) * 116, 30 + (i // 2) * 56, 106, 44, "mechanical")
    d.group("g3", "Design the behaviour", 550, 0, 250, 206)
    for i, (k, t) in enumerate((("control", "Control"), ("leds", "LEDs"), ("rf", "RF / EMC"))):
        d.box(k, t, 564 + (i % 2) * 116, 30 + (i // 2) * 56, 106, 44, "analysis")
    d.group("g4", "Run and watch", 0, 330, 250, 262)
    for i, (k, t) in enumerate((("emulation", "Emulation"), ("monitor", "Monitor"), ("performance", "Performance"), ("power", "Power"), ("hall", "Hall"), ("logs", "Logs"), ("firmware", "Firmware RE"))):
        d.box(k, t, 14 + (i % 2) * 116, 360 + (i // 2) * 56, 106, 44, "firmware")
    d.group("g5", "Reach the real hardware", 550, 330, 250, 206)
    for i, (k, t) in enumerate((("probe", "Debug probe"), ("loader", "FPGA loader"), ("bench", "Bench"), ("sdr", "SDR"), ("realparts", "Hardware"), ("computer", "Computer"))):
        d.box(k, t, 564 + (i % 2) * 116, 360 + (i // 2) * 56, 106, 44, "money")
    d.box("settings", "Settings", 347, 400, 106, 44)
    d.box("assistant", "AI assistant", 347, 460, 106, 44)
    d.link("g1", "design", "parts, pins").link("g2", "design", "models, code").link("g3", "design", "gains, effects")
    d.link("design", "g4", "sessions").link("design", "g5", "the same project").link("g5", "design", "measured runs", dashed=True)
    out.append(d)

    d = Diagram("service-docs", "Where a tool's documentation lives")
    d.group("svc", "The tool's own repository (a submodule under externals/)", 0, 0, 300, 190)
    d.box("readme", "README.md\nwhat it is · install · start", 20, 34, 260, 50, "free")
    d.box("guide", "docs/\nuser guide · first steps\nreference · troubleshooting", 20, 104, 260, 66, "free")
    d.box("manifest", "tools/docs/services.yml\nwhich pages to show", 370, 20, 220, 54)
    d.box("fetch", "fetch_service_docs.py\ncopies pages · fixes links\nwrites the Tools menu", 370, 104, 220, 66, "accent")
    d.group("site", "The embeddyn documentation site", 660, 0, 280, 280)
    d.box("svcpages", "docs/services/<tool>/\nthe tool's own pages", 680, 34, 240, 54, "free")
    d.box("tool", "docs/tools/<tool>.md\nonly: how embeddyn uses it", 680, 110, 240, 54)
    d.box("tab", "docs/lab/<tab>.md\nthe Lab tab that shows it", 680, 186, 240, 54)
    d.link("svc", "fetch").link("manifest", "fetch").link("fetch", "svcpages").link("tab", "tool").link("tool", "svcpages")
    out.append(d)

    d = Diagram("rf-flow", "An RF design from specification to copper")
    d.box("spec", "Specification\ngoals", 0, 40, 130, 54, "accent")
    d.box("design", "Design\nparts + variables", 180, 40, 140, 54)
    d.box("sim", "Simulate\nS-parameters", 370, 40, 130, 54, "analysis")
    d.box("check", "Goals met?", 550, 40, 120, 54, "accent")
    d.box("opt", "Optimise\nmove the variables", 370, 150, 130, 54, "analysis")
    d.box("yield", "Yield\nparts with tolerance", 720, 40, 150, 54, "analysis")
    d.box("export", "Export\nTouchstone · SPICE · copper", 720, 150, 190, 54, "money")
    d.link("spec", "design").link("design", "sim").link("sim", "check").link("check", "opt", "no").link("opt", "sim")
    d.link("check", "yield", "yes").link("yield", "export")
    out.append(d)

    d = Diagram("business-model", "embeddyn: everything open, money from what surrounds it")
    d.out = OUT.parents[1] / "reports"                            # it belongs to the business plan, not to the site
    d.group("free", "Open source for everyone (Apache-2.0) — never held back", 0, 0, 900, 150)
    for i, t in enumerate(("Co-simulation\nengine", "The Lab\nall 22 tabs", "Chip, board and\nsensor models", "The tools\n(submodules)", "Docs, tutorials\nlectures")):
        d.box(f"f{i}", t, 18 + i * 176, 40, 158, 80, "free")
    d.group("paid", "What customers pay for", 0, 200, 900, 300)
    d.box("p1", "Support subscription\nSLA · private help · LTS builds", 18, 240, 270, 60, "money")
    d.box("p2", "Model and board services\nyour chip, your board, your product\nemulated to order", 315, 240, 270, 72, "money")
    d.box("p3", "embeddyn Cloud\nhosted runs · CI fleets · team\nrun history", 612, 240, 270, 72, "money")
    d.box("p4", "Training and certification\ncourses built on the lectures", 18, 350, 270, 60, "money")
    d.box("p5", "Validated distribution\nsigned, tested, documented\nbuilds for regulated work", 315, 350, 270, 72, "money")
    d.box("p6", "Sponsorship and grants\nsilicon vendors · EU funds", 612, 350, 270, 60, "money")
    d.link("free", "paid", "adoption brings customers · their money funds the open code", both=True)
    out.append(d)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--force", action="store_true", help="write a diagram again even when its file exists (hand edits are lost)")
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for d in diagrams():
        path = getattr(d, "out", OUT) / f"{d.name}.drawio.svg"
        if args.names and d.name not in args.names:
            continue
        if path.exists() and not args.force:
            print(f"kept     {path.name} (use --force to write it again)")
            continue
        path.write_text(d.svg(), encoding="utf-8")
        print(f"written  {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
