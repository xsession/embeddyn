"""Import schematics that exist only as drawings: PDF prints (vector or scanned) and images (PNG, JPEG ...).

``scan(path)`` reads every page, finds the symbols (reference designator, value, pins with numbers and names), the
wires, junction dots, power ports and net labels, and returns a :class:`~..kicad_netlist.Netlist` plus a
:class:`~.assemble.ScanReport` saying what was guessed. ``scan_to_files`` also writes a KiCad netlist (which the
project importer reads like any other), a JSON report and an overlay picture per page to check the result.

PDFs exported by EDA tools are read as vectors (exact geometry and text); scanned PDF pages and image files are
read from pixels (line detection plus OCR with tesseract), which is less certain: check the overlay.
Assembly drawings (designators drawn where the parts sit) among the PDF pages are recognised and not read for nets:
they give each part its board side and place, and are checked against the schematic's parts.
See docs/guides/schematic-scan.md.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..kicad_netlist import Component, Netlist
from .assemble import ScanReport, _natural, assemble, write_kicad_netlist
from .connectivity import PageResult, analyse, is_power, is_refdes

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp"}


@dataclass
class ScanResult:
    netlist: Netlist
    report: ScanReport
    pages: list[PageResult]
    assembly: list = field(default_factory=list)            # the assembly drawings' pages (pcb_files Page)

    def placement(self) -> dict[str, dict]:
        """Where the assembly drawings show each part: side, drawing page and position on it (points)."""
        placed: dict[str, dict] = {}
        for page in self.assembly:
            for d in page.refs:
                placed.setdefault(d.ref, {"side": page.side, "page": page.index, "x": round(d.x, 1),
                                          "y": round(d.top, 1), "size": round(d.size, 1)})
        return placed


ASSEMBLY_WORDS = re.compile(r"(?i)assembl(y|ies)|placement|best[uü]ck\w*|beültet\w*|szerel[eé]\w*|implantation")


def is_assembly(page) -> bool:
    """An assembly drawing: designators and hardly any other words, or its title says so; no power symbols (a
    schematic has GND and supply names next to its parts)."""
    words = [t.text for t in page.texts if re.search(r"[^\W_]", t.text)]
    refs = sum(1 for w in words if is_refdes(w))
    if refs < 3 or sum(1 for w in words if is_power(w) and re.search("[A-Za-z]", w)) > 1:
        return False
    other = [w for w in words if not is_refdes(w) and len(w) > 1 and not w.isdigit()]
    titled = any(ASSEMBLY_WORDS.search(w) for w in words)
    return len(other) <= (1.0 if titled else 0.2) * refs


def read_pages(path: Path, pages: list[int] | None = None, dpi: int | None = None):
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from .pdf_vector import read_pdf
        return read_pdf(path, pages, dpi=dpi or 300)
    if suffix in IMAGE_SUFFIXES:
        from .raster import read_image
        return [read_image(path, dpi=dpi)]
    raise ValueError(f"{path}: not a PDF or an image ({', '.join(sorted(IMAGE_SUFFIXES))})")


def scan(paths: Path | list[Path], pages: list[int] | None = None, dpi: int | None = None,
         work: Path | None = None) -> ScanResult:
    """Scan one file, or several (the pages of one design: their nets join by name). ``work``: a folder for the
    pictures of assembly drawings."""
    files = [paths] if isinstance(paths, Path) else list(paths)
    results: list[PageResult] = []
    number = 0
    drawings: list[tuple[Path, object]] = []
    for file in files:
        for page in read_pages(file, pages, dpi):
            number += 1
            page.index = number
            if file.suffix.lower() == ".pdf" and not page.raster and is_assembly(page):
                drawings.append((file, page))
                continue
            result = analyse(page)
            if page.raster and result.unnamed_clusters:
                # symbols without a reference: read the text around them again, closer
                from .raster import reread_near
                if reread_near(page, [box for _, box, _ in result.unnamed_clusters]):
                    result = analyse(page)
            results.append(result)
    netlist, report = assemble(results, files[0])
    result = ScanResult(netlist=netlist, report=report, pages=results)
    if drawings:
        _add_assembly(result, drawings, work)
    return result


def _add_assembly(result: ScanResult, drawings: list, work: Path | None) -> None:
    from ..pcb_files.assembly_pdf import read_assembly
    netlist, notes = result.netlist, result.report.notes
    in_schematic = set(netlist.components)
    bom: dict = {}
    for file in dict.fromkeys(f for f, _ in drawings):
        numbers = {page.source_page: page.index for f, page in drawings if f == file}
        folder = work / f"assembly-{min(numbers.values())}" if work else None
        read = read_assembly(file, folder, dpi=200, known=in_schematic, pages=sorted(numbers))
        bom.update(read.bom)
        for page in read.pages:
            page.index, page.source = numbers[page.index], file
            result.assembly.append(page)
    placed = result.placement()
    for ref in list(placed) + list(bom):
        component = netlist.components.setdefault(ref, Component(ref=ref, value=""))
        if ref in bom:
            component.value = component.value or bom[ref].value or bom[ref].part_number
    sides = [f"{sum(1 for p in placed.values() if p['side'] == s)} on the {s}" for s in ("top", "bottom")
             if any(p["side"] == s for p in placed.values())]
    notes.append(f"assembly drawing: {len(placed)} parts placed ({', '.join(sides) or 'none'})")
    if not in_schematic:
        notes.append("an assembly drawing shows where the parts are, not their values or connections: scan it "
                     "together with the schematic to get the nets")
        return
    for text, refs in (("on the assembly drawing but not read from the schematic", set(placed) - in_schematic),
                       ("in the schematic but not found on the assembly drawing", in_schematic - set(placed))):
        if refs:
            notes.append(f"{text}: {', '.join(sorted(refs, key=_natural))}")


def scan_to_files(paths: Path | list[Path], out: Path, pages: list[int] | None = None, dpi: int | None = None,
                  overlay: bool = True) -> tuple[ScanResult, dict[str, Path]]:
    out.mkdir(parents=True, exist_ok=True)
    result = scan(paths, pages, dpi, work=out if overlay else None)
    files = {"netlist": write_kicad_netlist(result.netlist, out / "schematic.net")}
    report = out / "scan.json"
    data = result.report.to_dict()
    data["components"] = {ref: {"value": c.value, "page": c.sheet} for ref, c in result.netlist.components.items()}
    if result.assembly:
        data["placement"] = result.placement()
    data["nets"] = {n.name: [f"{x.ref}.{x.pin}" + (f" ({x.pin_name})" if x.pin_name else "") for x in n.nodes]
                    for n in result.netlist.nets}
    report.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    files["report"] = report
    if overlay:
        from .overlay import draw_overlay
        for page_result in result.pages:
            files[f"overlay{page_result.page.index}"] = draw_overlay(
                page_result, out / f"overlay-p{page_result.page.index}.png")
    return result, files
