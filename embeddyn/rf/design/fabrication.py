"""The copper as one file for the board maker: IPC-2581 (XML) and ODB++ (an archive)."""
from __future__ import annotations

import io
import tarfile
from typing import Any
from xml.sax.saxutils import quoteattr

_AROUND = 0.3e-3                                                                      # copper around a via's hole


def ipc2581(shape: dict[str, Any], name: str) -> str:
    """IPC-2581 revision B: stackup, outline, the copper's outlines with their nets, plated holes; millimetres."""
    mm = lambda v: f"{v * 1e3:.6f}".rstrip("0").rstrip(".") or "0"                         # noqa: E731
    n, s = quoteattr(name), shape["substrate"]
    x0, y0, x1, y1 = shape["box"]
    sizes = sorted({v["d"] for v in shape["vias"]})

    def polygon(points: Any, tag: str = "Polygon") -> str:
        p = [*points, points[0]]
        return f"<{tag}><PolyBegin x=\"{mm(p[0][0])}\" y=\"{mm(p[0][1])}\"/>" + "".join(f"<PolyStepSegment x=\"{mm(x)}\" y=\"{mm(y)}\"/>" for x, y in p[1:]) + f"</{tag}>"
    frame = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    features = lambda body: f"<Features><Location x=\"0\" y=\"0\"/><UserSpecial>{body}</UserSpecial></Features>"            # noqa: E731
    pads = "".join(f"<Set net=\"GND\"><Pad><Location x=\"{mm(v['x'])}\" y=\"{mm(v['y'])}\"/><StandardPrimitiveRef id=\"VIA{sizes.index(v['d']) + 1}\"/></Pad></Set>" for v in shape["vias"])
    top = "".join(f"<Set net={quoteattr(str(q.get('net') or 'none'))}>{features('<Contour>' + polygon(q['points']) + '</Contour>')}</Set>" for q in shape["shapes"])
    holes = "".join(f"<Set><Hole name=\"H{i + 1}\" diameter=\"{mm(v['d'])}\" platingStatus=\"VIA\" plusTol=\"0.05\" minusTol=\"0.05\" x=\"{mm(v['x'])}\" y=\"{mm(v['y'])}\"/></Set>" for i, v in enumerate(shape["vias"]))
    layers = [("TOP", "CONDUCTOR", "TOP", s["t"]), ("CORE", "DIELCORE", "INTERNAL", s["h"]), ("BOTTOM", "PLANE", "BOTTOM", s["t"])]
    drill = '<Layer name="DRILL" layerFunction="DRILL" side="ALL" polarity="POSITIVE"><Span fromLayer="TOP" toLayer="BOTTOM"/></Layer>' if holes else ""
    refs = "".join(f'<LayerRef name="{k}"/>' for k, *_ in layers) + ('<LayerRef name="DRILL"/>' if holes else "")
    circles = "".join(f'<EntryStandard id="VIA{i + 1}"><Circle diameter="{mm(d + _AROUND)}"/></EntryStandard>' for i, d in enumerate(sizes))
    stack = "".join(f'<StackupLayer layerOrGroupRef="{k}" thickness="{mm(t)}" tolPlus="0" tolMinus="0" sequence="{i + 1}"/>' for i, (k, _, _, t) in enumerate(layers))
    whole = mm(s["h"] + 2 * s["t"])
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<IPC-2581 revision="B" xmlns="http://webstds.ipc.org/2581" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<Content roleRef="Owner"><FunctionMode mode="FABRICATION"/><StepRef name={n}/>{refs}<DictionaryStandard units="MILLIMETER">{circles}</DictionaryStandard></Content>
<LogisticHeader><Role id="Owner" roleFunction="SENDER"/><Enterprise id="E1" code="NONE"/><Person name="embeddyn" enterpriseRef="E1" roleRef="Owner"/></LogisticHeader>
<Ecad name={n}><CadHeader units="MILLIMETER"/><CadData>
{"".join(f'<Layer name="{k}" layerFunction="{fn}" side="{side}" polarity="POSITIVE"/>' for k, fn, side, _ in layers)}{drill}
<Stackup name="BOARD" overallThickness="{whole}" tolPlus="0" tolMinus="0" whereMeasured="METAL"><StackupGroup name="ALL" thickness="{whole}" tolPlus="0" tolMinus="0">{stack}</StackupGroup></Stackup>
<Step name={n}><Datum x="0" y="0"/><Profile>{polygon(frame)}</Profile>
<LayerFeature layerRef="TOP">{top}{pads}</LayerFeature>
<LayerFeature layerRef="BOTTOM"><Set net="GND">{features("<Contour>" + polygon(frame) + "</Contour>")}</Set></LayerFeature>
{f'<LayerFeature layerRef="DRILL">{holes}</LayerFeature>' if holes else ""}</Step>
</CadData></Ecad>
</IPC-2581>
'''


def odb(shape: dict[str, Any], name: str) -> bytes:
    """An ODB++ job as .tgz: top copper, ground, plated holes and the outline; millimetres, symbols in micrometres."""
    job = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in name.lower())[:60] or "rf"
    mm = lambda v: f"{v * 1e3:.6f}"                                                       # noqa: E731
    x0, y0, x1, y1 = shape["box"]
    frame = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

    def surface(points: Any) -> list[str]:
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, [*points[1:], points[0]]))
        p = list(points) if area < 0 else list(points)[::-1]                                       # islands run clockwise
        return ["S P 0", f"OB {mm(p[0][0])} {mm(p[0][1])} I", *(f"OS {mm(x)} {mm(y)}" for x, y in [*p[1:], p[0]]), "OE", "SE"]

    def features(count: int, symbols: list[str], body: list[str]) -> str:
        return "\n".join(["UNITS=MM", f"F {count}", *(f"${i} {q}" for i, q in enumerate(symbols)), *body]) + "\n"
    sizes = sorted({v["d"] for v in shape["vias"]})
    spots = lambda grow: [f"P {mm(v['x'])} {mm(v['y'])} {sizes.index(v['d'])} P 0 0" for v in shape["vias"]]        # noqa: E731
    names = lambda grow: [f"r{(d + grow) * 1e6:g}" for d in sizes]                                               # noqa: E731
    rows = [("top", "SIGNAL"), ("bottom", "POWER_GROUND"), *([("drill", "DRILL")] if sizes else [])]
    matrix = ["STEP {", "    COL=1", "    NAME=PCB", "}", ""]
    for i, (k, kind) in enumerate(rows):
        matrix += ["LAYER {", f"    ROW={i + 1}", "    CONTEXT=BOARD", f"    TYPE={kind}", f"    NAME={k.upper()}", "    POLARITY=POSITIVE", f"    START_NAME={'TOP' if kind == 'DRILL' else ''}", f"    END_NAME={'BOTTOM' if kind == 'DRILL' else ''}", "    OLD_NAME=", "}", ""]
    files = {
        "misc/info": f"JOB_NAME={job}\nUNITS=MM\nODB_VERSION_MAJOR=8\nODB_VERSION_MINOR=1\nODB_SOURCE=embeddyn\nCREATION_DATE=\nSAVE_DATE=\nSAVE_APP=embeddyn\nSAVE_USER=\n",
        "matrix/matrix": "\n".join(matrix),
        "steps/pcb/stephdr": "UNITS=MM\nX_DATUM=0\nY_DATUM=0\nX_ORIGIN=0\nY_ORIGIN=0\nTOP_ACTIVE=0\nBOTTOM_ACTIVE=0\nRIGHT_ACTIVE=0\nLEFT_ACTIVE=0\nAFFECTING_BOM=\nAFFECTING_BOM_CHANGED=0\n",
        "steps/pcb/profile": features(1, [], surface(frame)),
        "steps/pcb/layers/top/features": features(len(shape["shapes"]) + len(shape["vias"]), names(_AROUND), [q for s in shape["shapes"] for q in surface(s["points"])] + spots(_AROUND)),
        "steps/pcb/layers/bottom/features": features(1, [], surface(frame)),
    }
    if sizes:
        files["steps/pcb/layers/drill/features"] = features(len(shape["vias"]), names(0), spots(0))
        files["steps/pcb/layers/drill/tools"] = "UNITS=MM\nTHICKNESS=0\nUSER_PARAMS=\n\n" + "\n".join(
            f"TOOLS {{\n    NUM={i + 1}\n    TYPE=VIA\n    TYPE2=STANDARD\n    MIN_TOL=0\n    MAX_TOL=0\n    BIT=\n    FINISH_SIZE={d * 1e6:g}\n    DRILL_SIZE={d * 1e6:g}\n}}\n" for i, d in enumerate(sizes))
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as tar:
        for path, text in files.items():
            info = tarfile.TarInfo(f"{job}/{path}")
            data = text.encode("ascii", "replace")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return raw.getvalue()


__all__ = ["ipc2581", "odb"]
