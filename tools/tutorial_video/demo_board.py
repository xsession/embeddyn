"""A made-up demo board for the board-files video: Gerbers with X2 attributes, drill files, a job file, a KiCad
placement file and an assembly drawing (PDF with a BOM), as a board house would get them.

    python3 demo_board.py OUT_DIR

The board (56 x 40 mm, two layers, black mask, ENIG): an STM32L476RGT6 (LQFP-64), four LEDs with their resistors on
PA5, PA6, PA7 and PB0, a push button on PC13, an 8 MHz crystal, a UART header (PA2/PA3), an SWD header, a 3.3 V
regulator and decoupling capacitors. Only the signal nets are routed on top; GND is the bottom layer. Nothing of it
is real: it exists to be read back by `embeddyn.mechatronics.importer.pcb_files` and turned into an emulated board.
"""
import json, sys
from pathlib import Path

W, H = 56.0, 40.0
CX, CY = 22.0, 22.0                                  # U1, LQFP-64 10 x 10 mm, pitch 0.5
L476 = {1: "VBAT", 2: "PC13", 3: "PC14", 4: "PC15", 5: "PH0", 6: "PH1", 7: "NRST", 8: "PC0", 9: "PC1", 10: "PC2",
        11: "PC3", 12: "VSSA", 13: "VDDA", 14: "PA0", 15: "PA1", 16: "PA2", 17: "PA3", 18: "VSS", 19: "VDD",
        20: "PA4", 21: "PA5", 22: "PA6", 23: "PA7", 24: "PC4", 25: "PC5", 26: "PB0", 27: "PB1", 28: "PB2",
        29: "PB10", 30: "PB11", 31: "VSS", 32: "VDD", 33: "PB12", 34: "PB13", 35: "PB14", 36: "PB15", 37: "PC6",
        38: "PC7", 39: "PC8", 40: "PC9", 41: "PA8", 42: "PA9", 43: "PA10", 44: "PA11", 45: "PA12", 46: "PA13",
        47: "VSS", 48: "VDDUSB", 49: "PA14", 50: "PA15", 51: "PC10", 52: "PC11", 53: "PC12", 54: "PD2", 55: "PB3",
        56: "PB4", 57: "PB5", 58: "PB6", 59: "PB7", 60: "PH3-BOOT0", 61: "PB8", 62: "PB9", 63: "VSS", 64: "VDD"}
U1_NETS = {"PC13": "BUTTON", "PH0": "OSC_IN", "PH1": "OSC_OUT", "NRST": "NRST", "PA2": "UART_TX", "PA3": "UART_RX",
           "PA5": "PA5", "PA6": "PA6", "PA7": "PA7", "PB0": "PB0", "PA13": "SWDIO", "PA14": "SWCLK",
           "VBAT": "+3V3", "VDDA": "+3V3", "VDD": "+3V3", "VDDUSB": "+3V3", "VSSA": "GND", "VSS": "GND",
           "PH3-BOOT0": "GND"}
LED_X = [16.0, 19.5, 23.0, 26.5]
LED_COLOURS = ["green", "yellow", "red", "blue"]


def u1_pin(k):
    """Pad centre of LQFP-64 pin k (pin 1 top left, counted counter-clockwise), Gerber coordinates (y up)."""
    o = -3.75 + ((k - 1) % 16) * 0.5
    side = (k - 1) // 16
    return [(CX - 5.7, CY - o), (CX + o, CY - 5.7), (CX + 5.7, CY + o), (CX - o, CY + 5.7)][side], side


def parts():
    """ref: (value, package, x, y, rotation, mpn, {pin: (x, y, aperture, net, name)})."""
    out = {}
    pads = {}
    for k, name in L476.items():
        (x, y), side = u1_pin(k)
        pads[str(k)] = (x, y, "QFPH" if side in (0, 2) else "QFPV", U1_NETS.get(name, ""), name)
    out["U1"] = ("STM32L476RGT6", "LQFP-64_10x10mm_P0.5mm", CX, CY, 0.0, "STM32L476RGT6", pads)
    for i, (x, colour) in enumerate(zip(LED_X, LED_COLOURS)):
        n = i + 1
        net = ["PA5", "PA6", "PA7", "PB0"][i]
        out[f"R{n}"] = ("330", "R_0603_1608Metric", x, 11.0, 270.0, "RC0603FR-07330RL",
                        {"1": (x, 11.8, "R0603V", net, ""), "2": (x, 10.2, "R0603V", f"LED{n}_A", "")})
        out[f"D{n}"] = (colour, "LED_0603_1608Metric", x, 7.5, 90.0, f"LED-0603-{colour.upper()}",
                        {"1": (x, 6.7, "R0603V", "GND", "K"), "2": (x, 8.3, "R0603V", f"LED{n}_A", "A")})
    out["SW1"] = ("SW_Push", "SW_SPST_B3U-1000P", 7.0, 30.0, 180.0, "B3U-1000P",
                  {"1": (8.7, 30.0, "SW", "BUTTON", ""), "2": (5.3, 30.0, "SW", "GND", "")})
    out["Y1"] = ("8MHz", "Crystal_SMD_5032-2Pin_5.0x3.2mm", 12.5, 22.8, 270.0, "ABM3-8.000MHZ",
                 {"1": (12.5, 24.65, "XTAL", "OSC_IN", ""), "2": (12.5, 20.95, "XTAL", "OSC_OUT", "")})
    out["C5"] = ("20p", "C_0603_1608Metric", 10.0, 24.65, 180.0, "GRM1885C1H200J",
                 {"1": (10.8, 24.65, "R0603", "OSC_IN", ""), "2": (9.2, 24.65, "R0603", "GND", "")})
    out["C6"] = ("20p", "C_0603_1608Metric", 10.0, 20.95, 180.0, "GRM1885C1H200J",
                 {"1": (10.8, 20.95, "R0603", "OSC_OUT", ""), "2": (9.2, 20.95, "R0603", "GND", "")})
    for n, x in zip((1, 2, 3, 4), (13.0, 16.0, 19.0, 22.0)):
        out[f"C{n}"] = ("100n", "C_0603_1608Metric", x, 31.8, 0.0, "CL10B104KB8NNNC",
                        {"1": (x - 0.8, 31.8, "R0603", "+3V3", ""), "2": (x + 0.8, 31.8, "R0603", "GND", "")})
    out["U2"] = ("AP2112K-3.3", "SOT-23-5", 40.0, 34.5, 0.0, "AP2112K-3.3TRG1",
                 {"1": (38.95, 33.45, "SOT", "+5V", "VIN"), "2": (40.0, 33.45, "SOT", "GND", "GND"),
                  "3": (41.05, 33.45, "SOT", "+5V", "EN"), "4": (41.05, 35.55, "SOT", "", "NC"),
                  "5": (38.95, 35.55, "SOT", "+3V3", "VOUT")})
    out["C7"] = ("1u", "C_0603_1608Metric", 36.0, 34.5, 90.0, "CL10A105KB8NNNC",
                 {"1": (36.0, 33.7, "R0603V", "GND", ""), "2": (36.0, 35.3, "R0603V", "+3V3", "")})
    out["C8"] = ("1u", "C_0603_1608Metric", 44.0, 34.5, 90.0, "CL10A105KB8NNNC",
                 {"1": (44.0, 33.7, "R0603V", "GND", ""), "2": (44.0, 35.3, "R0603V", "+5V", "")})
    header = lambda x, ys, nets: {str(k + 1): (x, y, "SQ" if k == 0 else "TH", net, "") for k, (y, net) in
                                  enumerate(zip(ys, nets))}
    out["J1"] = ("UART", "PinHeader_1x04_P2.54mm_Vertical", 4.5, 15.0, 0.0, "PH1-04",
                 header(4.5, [15.0, 12.46, 9.92, 7.38], ["+3V3", "UART_TX", "UART_RX", "GND"]))
    out["J3"] = ("SWD", "PinHeader_1x05_P2.54mm_Vertical", 51.0, 20.16, 0.0, "PH1-05",
                 header(51.0, [20.16, 17.62, 15.08, 12.54, 10.0], ["+3V3", "SWCLK", "SWDIO", "NRST", "GND"]))
    out["J2"] = ("5V", "PinHeader_1x02_P2.54mm_Vertical", 46.0, 37.0, 90.0, "PH1-02",
                 {"1": (46.0, 37.0, "SQ", "+5V", ""), "2": (48.54, 37.0, "TH", "GND", "")})
    return out


TOP = [  # (net, points): signal traces on the top layer
    ("PA5", [u1_pin(21)[0], (CX - 1.75, 13.5), (16.0, 13.5), (16.0, 11.8)]),
    ("PA6", [u1_pin(22)[0], (CX - 1.25, 12.7), (19.5, 12.7), (19.5, 11.8)]),
    ("PA7", [u1_pin(23)[0], (CX - 0.75, 12.7), (23.0, 12.7), (23.0, 11.8)]),
    ("PB0", [u1_pin(26)[0], (CX + 0.75, 13.5), (26.5, 13.5), (26.5, 11.8)]),
    ("BUTTON", [u1_pin(2)[0], (15.0, u1_pin(2)[0][1]), (15.0, 28.5), (8.7, 28.5), (8.7, 30.0)]),
    ("OSC_IN", [u1_pin(5)[0], (13.3, u1_pin(5)[0][1]), (13.3, 24.65), (10.8, 24.65)]),
    ("OSC_OUT", [u1_pin(6)[0], (14.0, u1_pin(6)[0][1]), (14.0, 20.95), (10.8, 20.95)]),
    ("UART_TX", [u1_pin(16)[0], (10.5, u1_pin(16)[0][1]), (10.5, 12.46), (4.5, 12.46)]),
    ("UART_RX", [u1_pin(17)[0], (u1_pin(17)[0][0], 14.0), (11.5, 14.0), (11.5, 9.92), (4.5, 9.92)]),
    ("SWDIO", [u1_pin(46)[0], (48.0, u1_pin(46)[0][1]), (48.0, 15.08), (51.0, 15.08)]),
    ("SWCLK", [u1_pin(49)[0], (u1_pin(49)[0][0], 29.5), (49.5, 29.5), (49.5, 17.62), (51.0, 17.62)]),
    ("+3V3", [(38.95, 35.55), (38.95, 37.0), (36.0, 37.0), (36.0, 35.3)]),
    ("+5V", [(46.0, 37.0), (44.0, 37.0), (44.0, 35.3)]),
    ("+5V", [(41.05, 33.45), (41.05, 32.4), (38.95, 32.4), (38.95, 33.45)]),
]
TOP += [(f"LED{n + 1}_A", [(x, 10.2), (x, 8.3)]) for n, x in enumerate(LED_X)] + \
    [("GND", [(x, 6.7), (x, 5.4)]) for x in LED_X] + [("GND", [(5.3, 30.0), (5.3, 32.0)])]
VIAS = [(x, 5.4, "GND") for x in LED_X] + [(5.3, 32.0, "GND"), (9.2, 26.2, "GND"), (9.2, 19.4, "GND"),
                                           (40.0, 31.6, "GND"), (36.0, 32.2, "GND")]
HOLES = [(3.5, 3.5), (W - 3.5, 3.5), (3.5, H - 3.5), (W - 3.5, H - 3.5)]


def c(v):
    return str(int(round(v * 1e6)))


def xy(x, y):
    return f"X{c(x)}Y{c(y)}"


APERTURES = {"R0603": "R,0.90000X0.95000", "R0603V": "R,0.95000X0.90000", "QFPH": "R,1.40000X0.30000",
             "QFPV": "R,0.30000X1.40000", "SW": "R,1.00000X1.70000", "XTAL": "R,2.00000X2.40000",
             "SOT": "R,0.60000X1.10000", "SQ": "R,1.70000X1.70000", "TH": "C,1.70000", "VIA": "C,0.60000",
             "TRACE": "C,0.25000", "EDGE": "C,0.10000", "SILK": "C,0.15000", "CLEAR": "C,1.20000"}
CODE = {name: 10 + k for k, name in enumerate(APERTURES)}


def gerber(function, body, polarity_negative=False):
    head = (f"G04 embeddyn demo board*\n%TF.GenerationSoftware,embeddyn,demo_board,1*%\n"
            f"%TF.FileFunction,{function}*%\n%TF.FilePolarity,{'Negative' if polarity_negative else 'Positive'}*%\n"
            "%FSLAX46Y46*%\n%MOMM*%\n")
    aps = "".join(f"%ADD{CODE[n]}{a}*%\n" for n, a in APERTURES.items())
    return head + aps + "G01*\n%LPD*%\n" + body + "M02*\n"


def copper(side, board):
    out = []
    for ref, (_, _, _, _, _, _, pads) in board.items():
        for pin, (x, y, ap, net, name) in pads.items():
            if side == "bottom" and ap not in ("SQ", "TH"):
                continue
            p = ",".join([ref, pin] + ([name] if name else []))
            out.append(f"%TO.P,{p}*%\n%TO.N,{net or f'unconnected-({ref}-Pad{pin})'}*%\n"
                       f"D{CODE[ap]}*\n{xy(x, y)}D03*\n%TD*%\n")
    for x, y, net in VIAS:
        out.append(f"%TO.N,{net}*%\nD{CODE['VIA']}*\n{xy(x, y)}D03*\n%TD*%\n")
    if side == "top":
        out.append(f"D{CODE['TRACE']}*\n")
        for net, pts in TOP:
            out.append(f"%TO.N,{net}*%\n{xy(*pts[0])}D02*\n" + "".join(f"{xy(*p)}D01*\n" for p in pts[1:]) + "%TD*%\n")
    else:                                            # a GND pour with clearance round every other hole
        m = 1.0
        out.append("%TO.N,GND*%\nG36*\n" + f"{xy(m, m)}D02*\n{xy(W - m, m)}D01*\n{xy(W - m, H - m)}D01*\n"
                   f"{xy(m, H - m)}D01*\n{xy(m, m)}D01*\nG37*\n%TD*%\n%ADD90C,3.00000*%\n%ADD91C,4.40000*%\n%LPC*%\n")
        for ref, (_, _, _, _, _, _, pads) in board.items():
            for pin, (x, y, ap, net, _) in pads.items():
                if ap in ("SQ", "TH") and net != "GND":
                    out.append(f"D90*\n{xy(x, y)}D03*\n")
        for x, y in HOLES:
            out.append(f"D91*\n{xy(x, y)}D03*\n")
        out.append("%LPD*%\n")
        for ref, (_, _, _, _, _, _, pads) in board.items():
            for pin, (x, y, ap, net, name) in pads.items():
                if ap in ("SQ", "TH") and net != "GND":
                    p = ",".join([ref, pin] + ([name] if name else []))
                    out.append(f"%TO.P,{p}*%\n%TO.N,{net}*%\nD{CODE[ap]}*\n{xy(x, y)}D03*\n%TD*%\n")
    return "".join(out)


def mask(side, board, paste=False):
    out = []
    for _, (_, _, _, _, _, _, pads) in board.items():
        for x, y, ap, _, _ in pads.values():
            th = ap in ("SQ", "TH")
            if (paste and th) or (side == "bottom" and not th):
                continue
            out.append(f"D{CODE[ap]}*\n{xy(x, y)}D03*\n")
    return "".join(out)


BODY = {"LQFP-64_10x10mm_P0.5mm": (10.2, 10.2), "R_0603_1608Metric": (1.6, 0.8), "C_0603_1608Metric": (1.6, 0.8),
        "LED_0603_1608Metric": (1.6, 0.8), "SW_SPST_B3U-1000P": (3.0, 2.5), "Crystal_SMD_5032-2Pin_5.0x3.2mm": (5.0, 3.2),
        "SOT-23-5": (2.9, 1.6)}


def silk(board):
    out = [f"D{CODE['SILK']}*\n"]
    for ref, (_, package, x, y, rot, _, pads) in board.items():
        if package.startswith("PinHeader"):
            xs = [p[0] for p in pads.values()]
            ys = [p[1] for p in pads.values()]
            box = (min(xs) - 1.27, min(ys) - 1.27, max(xs) + 1.27, max(ys) + 1.27)
        else:
            w, h = BODY.get(package, (2, 2))
            if rot % 180:
                w, h = h, w
            box = (x - w / 2 - 0.25, y - h / 2 - 0.25, x + w / 2 + 0.25, y + h / 2 + 0.25)
        x0, y0, x1, y1 = box
        out.append(f"{xy(x0, y0)}D02*\n{xy(x1, y0)}D01*\n{xy(x1, y1)}D01*\n{xy(x0, y1)}D01*\n{xy(x0, y0)}D01*\n")
    (x, y), _ = u1_pin(1)                                   # pin 1 mark of U1
    out.append(f"{xy(x - 1.1, y + 0.6)}D02*\n{xy(x - 0.7, y + 0.6)}D01*\n")
    return "".join(out)


def outline():
    pts = [(0, 0), (W, 0), (W, H), (0, H), (0, 0)]
    return f"D{CODE['EDGE']}*\n{xy(*pts[0])}D02*\n" + "".join(f"{xy(x, y)}D01*\n" for x, y in pts[1:])


def drills(board):
    vias = [(x, y) for x, y, _ in VIAS]
    pins = [(x, y) for _, (_, _, _, _, _, _, pads) in board.items() for x, y, ap, _, _ in pads.values()
            if ap in ("SQ", "TH")]
    fmt = lambda x, y: f"X{x:.3f}Y{y:.3f}\n"
    pth = ("M48\n; DRILL file embeddyn demo board\n; FORMAT={-:-/ absolute / metric / decimal}\n"
           "; #@! TF.FileFunction,Plated,1,2,PTH\nFMAT,2\nMETRIC\n; #@! TA.AperFunction,Plated,PTH,ViaDrill\n"
           "T1C0.300\n; #@! TA.AperFunction,Plated,PTH,ComponentDrill\nT2C1.000\n%\nG90\nG05\nT1\n" +
           "".join(fmt(x, y) for x, y in vias) + "T2\n" + "".join(fmt(x, y) for x, y in pins) + "T0\nM30\n")
    npth = ("M48\n; #@! TF.FileFunction,NonPlated,1,2,NPTH\nFMAT,2\nMETRIC\nT1C3.200\n%\nG90\nG05\nT1\n" +
            "".join(fmt(x, y) for x, y in HOLES) + "T0\nM30\n")
    return pth, npth


def pos(board):
    lines = ["### Footprint positions - created by embeddyn demo_board ###", "## Unit = mm, Angle = deg.",
             "## Side : top", "# Ref     Val              Package                                  PosX       PosY       Rot  Side"]
    for ref in sorted(board, key=lambda r: (r.rstrip("0123456789"), int(r[len(r.rstrip("0123456789")):]))):
        val, pkg, x, y, rot, _, _ = board[ref]
        lines.append(f"{ref:<9} {val:<16} {pkg:<40} {x:9.4f} {y:9.4f} {rot:9.4f}  top")
    lines.append("## End")
    return "\n".join(lines) + "\n"


def pdf(path, pages, width=842, height=595):
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None,
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for content in pages:
        stream = content.encode("latin-1")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{content}\nendstream")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] "
                       f"/Resources << /Font << /F1 3 0 R >> >> /Contents {len(objects)} 0 R >>")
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
    Path(path).write_bytes(bytes(out))


def text(x, y, s, size=7.0, centred=False):
    if centred:
        x -= 0.6 * size * len(s) / 2
        y -= 0.35 * size
    return f"BT /F1 {size} Tf {x:.2f} {y:.2f} Td ({s}) Tj ET"


def assembly(board):
    k, x0, y0 = 7.0, 40.0, 150.0                       # 7 pt/mm, the board's lower left corner
    ops = [f"0.8 w {x0} {y0} {W * k} {H * k} re S", "0.3 w"]
    for ref, (_, package, x, y, rot, _, pads) in board.items():
        ops.append(text(x0 + k * x, y0 + k * y, ref, 5, centred=True))
    ops.append(text(x0, y0 - 25, "Demo board rev A - assembly drawing, top side (dimensions in mm)", 9))
    ops.append(text(x0, y0 + H * k + 15, "56 x 40 mm, 2 layers, 1.6 mm FR-4, black mask, ENIG", 8))
    rows = [("Designator", "Qty", "Value", "Package", "MPN")]
    groups = {}
    for ref, (val, pkg, _, _, _, mpn, _) in board.items():
        groups.setdefault((val, pkg, mpn), []).append(ref)
    for (val, pkg, mpn), refs in sorted(groups.items(), key=lambda g: g[1][0]):
        rows.append((",".join(refs), str(len(refs)), val, pkg.split("_")[0], mpn))
    cols = [470, 560, 590, 650, 730]
    for n, row in enumerate(rows):
        for x, cell in zip(cols, row):
            ops.append(text(x, 520 - 14 * n, cell, 7))
    ops.append(text(470, 540, "Bill of materials", 10))
    return "\n".join(ops)


def main():
    out = Path(sys.argv[1])
    fab = out / "fab"
    fab.mkdir(parents=True, exist_ok=True)
    board = parts()
    layers = [("F_Cu", "Copper,L1,Top", copper("top", board)), ("B_Cu", "Copper,L2,Bot", copper("bottom", board)),
              ("F_Mask", "Soldermask,Top", mask("top", board)), ("B_Mask", "Soldermask,Bot", mask("bottom", board)),
              ("F_Paste", "Paste,Top", mask("top", board, paste=True)), ("F_Silkscreen", "Legend,Top", silk(board)),
              ("Edge_Cuts", "Profile,NP", outline())]
    for name, function, body in layers:
        (fab / f"demo-{name}.gbr").write_text(gerber(function, body))
    pth, npth = drills(board)
    (fab / "demo-PTH.drl").write_text(pth)
    (fab / "demo-NPTH.drl").write_text(npth)
    (fab / "demo-job.gbrjob").write_text(json.dumps({
        "Header": {"GenerationSoftware": {"Vendor": "embeddyn", "Application": "demo_board"}},
        "GeneralSpecs": {"ProjectId": {"Name": "demo"}, "Size": {"X": W, "Y": H}, "LayerNumber": 2,
                         "BoardThickness": 1.6, "Finish": "ENIG"},
        "MaterialStackup": [{"Type": "Legend", "Color": "White"}, {"Type": "SolderMask", "Color": "Black"},
                            {"Type": "Copper"}, {"Type": "Dielectric", "Material": "FR4"}, {"Type": "Copper"},
                            {"Type": "SolderMask", "Color": "Black"}]}, indent=1))
    (out / "demo-top.pos").write_text(pos(board))
    pdf(out / "demo-assembly.pdf", [assembly(board)])
    print("\n".join(str(p) for p in sorted(out.rglob("*")) if p.is_file()))


if __name__ == "__main__":
    main()
