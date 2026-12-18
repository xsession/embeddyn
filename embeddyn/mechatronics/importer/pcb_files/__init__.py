"""Read a board from its manufacturing files: Gerber (RS-274X with X2 attributes) and Excellon drill files, a
pick-and-place (centroid / CPL) file, an IPC-D-356 netlist and an assembly drawing PDF (with a BOM table).

``read_files(inputs, drills, placements, ipc, pdfs, work)`` returns a ``FilesResult``: parts (reference, value,
package, part number, side, centre, rotation, pins with positions and whether the number was guessed), nets, the
layers found and notes. ``write_all`` writes the same files as the photo reader (``pcb_photo``): ``board.net``
(KiCad netlist), ``board.json``, ``overlay-top.png`` / ``overlay-bottom.png`` and ``schematic.svg``.

Nets are exact when the Gerbers carry X2 net/pin attributes (KiCad 6+) or an IPC-D-356 netlist is given; else they
are traced from the drawn copper, joined through plated holes. See docs/guides/pcb-files.md.
"""
from .board import BoardPart, FilesResult, Pin, normalise_package, number_part, read_files
from .output import netlist, report, schematic_svg, write_all

__all__ = ["BoardPart", "FilesResult", "Pin", "read_files", "write_all", "netlist", "report", "schematic_svg",
           "normalise_package", "number_part"]
