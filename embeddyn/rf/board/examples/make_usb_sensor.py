"""Writes ``usb_sensor.kicad_pcb``: a small four-layer board with faults to find (a mismatched USB pair, a clock over a gap in the
ground, flash lines of unequal length, a supply that goes through a narrow neck). Run it to make the file again."""
from pathlib import Path

NETS = ["", "GND", "+3V3", "VBUS", "USB_DP", "USB_DN", "QSPI_CLK", "QSPI_D0", "QSPI_D1", "QSPI_D2", "QSPI_D3", "QSPI_CS", "SENS_CLK", "RF_IN", "LED"]
out: list[str] = []


def net(name: str) -> str:
    return f'(net {NETS.index(name)})'


def track(name: str, layer: str, w: float, *points: tuple[float, float]) -> None:
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        out.append(f'(segment (start {ax:g} {ay:g}) (end {bx:g} {by:g}) (width {w:g}) (layer "{layer}") {net(name)})')


def via(name: str, x: float, y: float) -> None:
    out.append(f'(via (at {x:g} {y:g}) (size 0.5) (drill 0.25) (layers "F.Cu" "B.Cu") {net(name)})')


def zone(name: str, layer: str, *points: tuple[float, float]) -> None:
    pts = " ".join(f"(xy {x:g} {y:g})" for x, y in points)
    out.append(f'(zone {net(name)} (net_name "{name}") (layer "{layer}") (hatch edge 0.5) (connect_pads (clearance 0.2)) (min_thickness 0.2) (fill yes (thermal_gap 0.3) (thermal_bridge_width 0.3))\n'
               f'  (polygon (pts {pts}))\n  (filled_polygon (layer "{layer}") (pts {pts})))')


def part(ref: str, value: str, name: str, x: float, y: float, pads: list[tuple[str, float, float, float, float, str]]) -> None:
    rows = "\n".join(f'  (pad "{n}" smd rect (at {px:g} {py:g}) (size {w:g} {h:g}) (layers "F.Cu" "F.Mask" "F.Paste") (net {NETS.index(k)} "{k}"))' for n, px, py, w, h, k in pads)
    out.append(f'(footprint "{name}" (layer "F.Cu") (at {x:g} {y:g})\n  (property "Reference" "{ref}" (at 0 -2) (layer "F.SilkS")) (property "Value" "{value}" (at 0 2) (layer "F.Fab"))\n{rows})')


def cap(ref: str, value: str, size: str, x: float, y: float, name: str = "+3V3") -> None:
    d, w = {"0402": (0.48, 0.56), "0805": (0.95, 1.0)}[size]
    part(ref, value, f"Capacitor_SMD:C_{size}", x, y, [("1", -d, 0, w, w * 1.1, name), ("2", d, 0, w, w * 1.1, "GND")])
    for s, n in ((-1, name), (1, "GND")):
        track(n, "F.Cu", 0.3, (x + s * d, y), (x + s * d, y + 0.8))
        via(n, x + s * d, y + 0.8)


part("J1", "USB_C", "Connector_USB:USB_C", 3, 20, [("A4", 0, -4, 1, 0.6, "VBUS"), ("A6", 0, -0.25, 1, 0.3, "USB_DP"), ("A7", 0, 0.25, 1, 0.3, "USB_DN"), ("A1", 0, 4, 1, 0.6, "GND")])
part("U1", "MCU", "Package_QFP:LQFP-48", 34, 20, [
    ("1", -3.6, -0.25, 1, 0.3, "USB_DP"), ("2", -3.6, 0.25, 1, 0.3, "USB_DN"), ("3", -3.6, 2.5, 1, 0.3, "+3V3"), ("4", -3.6, 3.5, 1, 0.3, "GND"),
    ("5", 3.6, -2.5, 1, 0.3, "QSPI_CLK"), ("6", 3.6, -1.5, 1, 0.3, "QSPI_D0"), ("7", 3.6, -0.5, 1, 0.3, "QSPI_D1"), ("8", 3.6, 0.5, 1, 0.3, "QSPI_D2"), ("9", 3.6, 1.5, 1, 0.3, "QSPI_D3"), ("10", 3.6, 2.5, 1, 0.3, "QSPI_CS"),
    ("11", 3.6, 4, 1, 0.3, "+3V3"), ("12", 3.6, 5, 1, 0.3, "GND"), ("13", 0, 6, 0.3, 1, "SENS_CLK"), ("14", 2, 6, 0.3, 1, "RF_IN"), ("15", -2, 6, 0.3, 1, "LED")])
part("U2", "AP2112K-3.3", "Package_TO_SOT_SMD:SOT-23-5", 8, 8, [("1", 0, 0, 0.8, 0.6, "VBUS"), ("2", 0, 1.2, 0.8, 0.6, "GND"), ("5", 2.6, 0, 0.8, 0.6, "+3V3")])
part("U3", "W25Q64", "Package_SO:SOIC-8", 56, 20, [("6", 0, -2.5, 1, 0.5, "QSPI_CLK"), ("5", 0, -1.5, 1, 0.5, "QSPI_D0"), ("2", 0, -0.5, 1, 0.5, "QSPI_D1"), ("3", 0, 0.5, 1, 0.5, "QSPI_D2"), ("7", 0, 1.5, 1, 0.5, "QSPI_D3"), ("1", 0, 2.5, 1, 0.5, "QSPI_CS"), ("8", 0, 4, 1, 0.5, "+3V3"), ("4", 0, 5.2, 1, 0.5, "GND")])
part("U4", "SENSOR", "Package_LGA:LGA-14", 58, 36, [("1", 0, 0, 0.6, 0.4, "SENS_CLK"), ("2", 0, 1.2, 0.6, 0.4, "+3V3"), ("3", 0, 2.4, 0.6, 0.4, "GND")])
part("J2", "SMA", "Connector_Coaxial:U.FL", 36, 38, [("1", 0, 0, 1, 1, "RF_IN"), ("2", 2, 0, 1, 1, "GND")])

# USB: right at first, then wider apart than it should be, and one side takes a detour
track("USB_DP", "F.Cu", 0.2, (3, 19.75), (4.2, 19.8), (14, 19.8), (15, 19.2), (22, 19.2), (23, 19.8), (29, 19.8), (30.4, 19.75))
track("USB_DN", "F.Cu", 0.2, (3, 20.25), (4.2, 20.2), (14, 20.2), (15, 20.8), (16, 20.8), (16, 24.8), (17, 24.8), (17, 20.8), (22, 20.8), (23, 20.2), (29, 20.2), (30.4, 20.25))
# flash: one line is much longer
for i, (n, y) in enumerate((("QSPI_CLK", 17.5), ("QSPI_D0", 18.5), ("QSPI_D1", 19.5), ("QSPI_D2", 20.5), ("QSPI_D3", 21.5), ("QSPI_CS", 22.5))):
    if n == "QSPI_CLK":
        track(n, "F.Cu", 0.13, (37.6, y), (40, y), (40, 5), (52, 5), (52, y), (56, y))
    else:
        track(n, "F.Cu", 0.13, (37.6, y), (56, y))
# the sensor's clock changes layer without a ground via, and crosses the gap in the supply plane on the way
track("SENS_CLK", "F.Cu", 0.13, (34, 26), (34, 29))
via("SENS_CLK", 34, 29)
track("SENS_CLK", "B.Cu", 0.13, (34, 29), (34, 34), (55, 34))
via("SENS_CLK", 55, 34)
track("SENS_CLK", "F.Cu", 0.13, (55, 34), (55, 36), (58, 36))
track("RF_IN", "F.Cu", 0.2, (36, 26), (36, 38))
track("LED", "F.Cu", 0.15, (32, 26), (32, 31), (20, 31))
part("R1", "1k", "Resistor_SMD:R_0402", 19.5, 31, [("1", 0.5, 0, 0.5, 0.5, "LED"), ("2", -0.5, 0, 0.5, 0.5, "GND")])
# supplies
track("VBUS", "F.Cu", 0.8, (3, 16), (3, 8), (8, 8))
track("+3V3", "F.Cu", 0.6, (10.6, 8), (13, 8))
via("+3V3", 13, 8)
via("+3V3", 13, 8.7)
for x, y, x2, y2 in ((30.4, 22.5, 28.5, 22.5), (37.6, 24, 39.5, 24), (56, 24, 58, 24), (58, 37.2, 60, 37.2)):
    track("+3V3", "F.Cu", 0.3, (x, y), (x2, y2))
    via("+3V3", x2, y2)
for x, y, x2, y2 in ((30.4, 23.5, 28.5, 23.5), (37.6, 25, 39.5, 25), (56, 25.2, 58, 25.2), (58, 38.4, 60, 38.4), (3, 24, 5, 24), (8, 9.2, 6, 9.2), (38, 38, 40, 38), (19, 31, 18, 31)):
    track("GND", "F.Cu", 0.3, (x, y), (x2, y2))
    via("GND", x2, y2)
cap("C1", "10u", "0805", 15.5, 10.5)
cap("C2", "100n", "0402", 27, 26)
cap("C3", "100n", "0402", 41.5, 27)
cap("C4", "100n", "0402", 61, 21)
cap("C5", "1u", "0402", 27, 14)
zone("GND", "In1.Cu", (0.5, 0.5), (64.5, 0.5), (64.5, 41.5), (0.5, 41.5))
# the 3.3 V plane: two halves joined by a neck of 1 mm
zone("+3V3", "In2.Cu", (0.5, 0.5), (44, 0.5), (44, 12), (46, 12), (46, 0.5), (64.5, 0.5), (64.5, 41.5), (46, 41.5), (46, 13), (44, 13), (44, 41.5), (0.5, 41.5))

STACK = """(stackup (layer "F.SilkS" (type "Top Silk Screen")) (layer "F.Mask" (type "Top Solder Mask") (thickness 0.02) (epsilon_r 3.5) (loss_tangent 0.02))
  (layer "F.Cu" (type "copper") (thickness 0.035)) (layer "dielectric 1" (type "prepreg") (thickness 0.11) (material "FR4") (epsilon_r 4.2) (loss_tangent 0.018))
  (layer "In1.Cu" (type "copper") (thickness 0.0175)) (layer "dielectric 2" (type "core") (thickness 1.235) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.018))
  (layer "In2.Cu" (type "copper") (thickness 0.0175)) (layer "dielectric 3" (type "prepreg") (thickness 0.11) (material "FR4") (epsilon_r 4.2) (loss_tangent 0.018))
  (layer "B.Cu" (type "copper") (thickness 0.035)) (layer "B.Mask" (type "Bottom Solder Mask") (thickness 0.02) (epsilon_r 3.5) (loss_tangent 0.02)) (copper_finish "ENIG"))"""


def text() -> str:
    nets = "\n".join(f'(net {i} "{n}")' for i, n in enumerate(NETS))
    return (f'(kicad_pcb (version 20240108) (generator "embeddyn") (general (thickness 1.6)) (paper "A4")\n(layers (0 "F.Cu" signal) (1 "In1.Cu" power) (2 "In2.Cu" power) (31 "B.Cu" signal) '
            f'(37 "F.SilkS" user) (39 "F.Mask" user) (35 "F.Paste" user) (38 "B.Mask" user) (44 "Edge.Cuts" user) (49 "F.Fab" user))\n(setup {STACK})\n{nets}\n' + "\n".join(out)
            + '\n(gr_rect (start 0 0) (end 65 42) (stroke (width 0.1) (type default)) (fill none) (layer "Edge.Cuts"))\n)\n')


if __name__ == "__main__":
    Path(__file__).with_name("usb_sensor.kicad_pcb").write_text(text(), encoding="utf-8")
