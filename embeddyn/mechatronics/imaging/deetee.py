"""X-ray detector modules of Detection Technology (https://www.deetee.com): what their product pages say, read in January 2027.

Only what a page states is here; what it does not state is not filled in from elsewhere. `detectors.py` builds detectors of them: it says for every
number whether the page states it, it follows from others, it was chosen, or the user gave it from the maker's data sheet. Names and marks are the
maker's; embeddyn is not connected with it.

Keys of a module: ``kind`` tile (many of them make a CT detector), line (a camera as long as it is), panel (a picture at once); ``columns`` across
and ``rows`` along the table or belt, with ``pitch`` [across, along] in mm; ``pitches`` and ``lengths``: the choices, or [shortest, longest] as ``range``;
``kv``: what it is made for; ``time``: integration, us; ``charge``: full scale, pC; ``range_db`` or ``range_steps``: full scale over noise;
``belt``: m/s it follows; ``fps``: pictures/s without binning; ``watts``; ``link``: Gbit/s; ``lacks``: what must come from the data sheet.
"""
from __future__ import annotations

from typing import Any

SITE = "https://www.deetee.com"
READ = "2027-01-01"

_ACE = {"kind": "tile", "group": "CT", "scintillator": "gos", "bits": 24, "lacks": ["pitch_across", "pitch_along", "columns", "rows"]}
_ACE16 = {**_ACE, "time": [200, 100000], "charge": [6.25, 150]}
_LINE = {"kind": "line", "group": "Line scan"}
_PANEL = {"kind": "panel", "group": "Flat panel", "bits": 16, "link": 10.0}

MODULES: dict[str, dict[str, Any]] = {
    "x-tile-hs": {"name": "X-Tile HS", "page": "/product/x-tile-hs-detector-module/", "kind": "tile", "group": "CT", "text": "A tile with 32 rows that fits to others on all four sides, for turning and standing CT.",
                  "columns": 16, "rows": 32, "pitch": [1.06, 1.12], "size": [16.86, 35.74, 11.35], "scintillator": "gos", "bits": 24, "time": [50, 1600], "range_db": 121, "crosstalk_most": 0.10, "watts": 0.65,
                  "board": {"name": "X-Tile HS DAS", "across": 2, "along": 4, "watts": 4.0, "pixels": 4096, "size": [132, 55, 12.5]}},
    "x-tile": {"name": "X-Tile", "page": "/product/x-tile-ct-detector-module/", "kind": "tile", "group": "CT", "text": "The first tile of the family: 512 channels, 24 bits, up to 17 000 samples a second.",
               "columns": 16, "rows": 32, "scintillator": "gos", "bits": 24, "time": [1e6 / 17000, None], "lacks": ["pitch_across", "pitch_along"]},
    "x-ace-64-hs": {"name": "X-ACE 64 HS", "page": "/product/x-ace-64-hs/", "text": "A module on an aluminium bracket for CT with 64 slices.", **_ACE, "slices": 64},
    "x-ace-32-hs": {"name": "X-ACE 32 HS", "page": "/product/x-ace-32-hs/", "text": "The same bracket for 32 slices.", **_ACE, "slices": 32},
    "x-ace-32": {"name": "X-ACE 32", "page": "/product/x-ace-32/", "text": "Cards for 32 slices, 20 mm at the axis, 24 bits.", **_ACE16, "slices": 32, "covers": 20},
    "x-ace-16-hd": {"name": "X-ACE 16 HD", "page": "/product/x-ace-16-hd/", "text": "Cards for 16 slices, 20 mm at the axis, 24 bits.", **_ACE16, "slices": 16, "covers": 20},
    "aurora-ct": {"name": "Aurora CT", "page": "/product/aurora-ct/", "text": "Cards of 512 channels for baggage CT with 16 to 64 slices, one or two energies.", "kind": "tile", "group": "CT", "pixels": 512, "bits": 20, "link": 1.6,
                  "most": 80, "lacks": ["pitch_across", "pitch_along", "columns", "rows"]},

    "x-scan-c": {"name": "X-Scan C", "page": "/product/x-scan-c/", "text": "A slim, tight camera for food on a belt.", **_LINE, "kv": [40, 160], "pitches": [0.4, 0.8], "range": {"0.4": [307, 922], "0.8": [307, 512]}, "belts": {"0.4": 2, "0.8": 6}, "link": 1.0},
    "x-scan-f": {"name": "X-Scan F", "page": "/product/x-scan-f/", "text": "For sorting and for testing materials, one or two energies.", **_LINE, "kv": [40, 225], "pitches": [0.4, 1.5], "range": [307, 1638], "range_steps": 16000, "belt": 8, "link": 1.0, "dual": True},
    "x-scan-p": {"name": "X-Scan P", "page": "/product/x-scan-p/", "text": "Two energies, for food and recycling.", **_LINE, "kv": [40, 110], "pitches": [0.4, 0.8], "lengths": [614], "range_steps": 16000, "bits": 16, "belt": 4, "link": 1.0, "dual": True},
    "x-scan-h": {"name": "X-Scan H", "page": "/product/x-scan-h/", "text": "For thick metal: cadmium tungstate in single pixels.", **_LINE, "kv": [225, 800], "pitches": [0.2, 0.4], "scintillator": "cdwo4", "range_steps": 16000, "link": 1.0, "lacks": ["length"]},
    "x-scan-m": {"name": "X-Scan M", "page": "/product/x-scan-m/", "text": "Modules that make arrays of up to 4.1 m with one controller.", **_LINE, "kv": [450, 9000], "pitches": [0.2, 0.4], "lengths": [410, 614, 820], "time": [200, 128000], "link": 1.0, "longest": 4100},
    "x-scan-t01": {"name": "X-Scan T01", "page": "/product/x-scan-t-t01/", "text": "Many rows follow the belt and add up (TDI): less noise at the same dose.", **_LINE, "kv": [20, 120], "pitches": [0.4], "range": [307, 820], "range_steps": 4500, "belt": 3, "link": 1.0, "tdi": True},
    "x-scan-t02": {"name": "X-Scan T02", "page": "/product/x-scan-t02-series/", "text": "TDI with pixels of 50 um, for batteries.", **_LINE, "kv": [20, 200], "pitches": [0.05, 0.1, 0.2, 0.4], "lengths": [200, 400], "belt": 1.5, "link": 10.0, "tdi": True},
    "x-scan-u": {"name": "X-Scan U", "page": "/product/x-scan-u/", "text": "Bent like a U around a tyre. Built straight here.", **_LINE, "kv": [30, 160], "pitches": [0.4, 0.8], "range": [1382, 3379], "range_steps": 4000, "bits": 16, "time": [290, None], "link": 1.0},
    "x-scan-d": {"name": "X-Scan D", "page": "/product/x-scan-d/", "text": "Two rows for lorries and containers.", **_LINE, "kv": [450, 15000], "range_db": 95, "link": 1.0, "dual": True, "lacks": ["pitch_across", "length"]},
    "x-cargo": {"name": "X-Cargo", "page": "/product/x-cargo/", "text": "Up to eight rows for containers that drive by.", **_LINE, "scintillator": "csi", "bits": 20, "lines": 1000, "lengths": [147.2], "link": 10.0, "most": 80, "megavolts": True, "dual": True, "lacks": ["pitch_across"]},
    "ava-zero": {"name": "AVA Zero", "page": "/product/ava/", "text": "Two energies on one board, for baggage.", **_LINE, "pitches": [1.575], "scintillator": "csi", "belt": 0.4, "dual": True, "lacks": ["length"]},
    "ava-air": {"name": "AVA Air", "page": "/product/ava/", "text": "Two energies with ceramic pixels.", **_LINE, "pitches": [1.575, 2.5], "scintillator": "gos", "belt": 0.5, "dual": True, "lacks": ["length"]},
    "ava-pro": {"name": "AVA Pro", "page": "/product/ava/", "text": "The same for fast belts.", **_LINE, "pitches": [1.575, 2.5], "scintillator": "gos", "belt": 8, "dual": True, "lacks": ["length"]},
    "ava-tdi": {"name": "AVA TDI", "page": "/product/ava/", "text": "Many rows that follow the belt and add up.", **_LINE, "pitches": [0.7875, 1.575], "belt": 4, "dual": True, "tdi": True, "lacks": ["length"]},
    "aurora": {"name": "Aurora", "page": "/product/aurora-x-ray-detector-series/", "text": "Boards for arrays in baggage and vehicle scanners.", **_LINE, "pitches": [1.2, 1.5, 1.6, 2.5], "link": 1.0, "dual": True, "lacks": ["length"]},
    "x-card": {"name": "X-Card", "page": "/product/x-card-0-2-to-2-5mm/", "text": "Cards that stand end to end and make long arrays.", **_LINE, "kv": [30, 160], "pitches": [0.2, 0.4, 0.8, 1.5, 1.6, 2.5], "range_steps": 16000, "most": 80, "lacks": ["length"]},

    "x-panel-3030z": {"name": "X-Panel 3030z FDI", "page": "/x-ray-flat-panel-detectors/x-panel-3030z-fdi-csv-tg-xm/", "text": "30 x 30 cm with pixels of 0.1 mm, for electronics and batteries.", **_PANEL, "columns": 3072, "rows": 3072, "pitch": [0.099, 0.099],
                      "scintillator": "csi", "kv": [None, 350], "fps": 40, "watts": 36, "size": [344, 341, 39]},
    "x-panel-4343z-fdi": {"name": "X-Panel 4343z FDI", "page": "/x-ray-flat-panel-detectors/x-panel-4343z-fdi-csv-tg-m/", "text": "43 x 43 cm for industrial CT.", **_PANEL, "columns": 3072, "rows": 3072, "pitch": [0.14, 0.14], "scintillator": "csi", "kv": [None, 350],
                          "fps": 40, "watts": 35, "size": [470, 470, 32.5]},
    "x-panel-4343z-fdm": {"name": "X-Panel 4343z FDM", "page": "/x-ray-flat-panel-detectors/x-panel-4343z-fdm-csv-tg/", "text": "43 x 43 cm for moving pictures in hospitals.", **_PANEL, "columns": 3072, "rows": 3072, "pitch": [0.14, 0.14], "scintillator": "csi", "fps": 40,
                          "watts": 35, "size": [470, 470, 32.5]},
    "x-panel-4386a": {"name": "X-Panel 4386a FPM", "page": "/x-ray-flat-panel-detectors/x-panel-4386a-fpm-csv-tg/", "text": "43 x 86 cm on one glass, for cone-beam CT.", **_PANEL, "columns": 6144, "rows": 3072, "pitch": [0.14, 0.14], "scintillator": "csi", "fps": 15, "watts": 42,
                      "size": [940, 510, 32]},
    "x-panel-43108a": {"name": "X-Panel 43108a FQI-GHC", "page": "/x-ray-flat-panel-detectors/x-panel-43108a-fqi-ghc-tg-h-eu/", "text": "43 x 108 cm for accelerators up to 16 MV.", **_PANEL, "columns": 7680, "rows": 3072, "pitch": [0.14, 0.14], "scintillator": "gos",      # DRZ-High, a screen of it
                       "kv": [40, 16000], "fps": 7.5, "watts": 42, "size": [1200, 650, 40]},
}
# what stands between the modules and the computer, from https://www.deetee.com/aida-ct-detector-system/ : Gbit/s, modules' channels
COLLECTORS = ({"name": "X-DCB2x", "link": 3.7, "channels": 16}, {"name": "HS DCB", "link": 8.0, "channels": 4})


def page(ident: str) -> str:
    return SITE + MODULES[ident]["page"]
