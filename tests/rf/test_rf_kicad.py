"""KiCad's plugin against a stand-in for kicad-python: the names and units of its 0.9 interface, none of KiCad itself."""
from __future__ import annotations

import importlib
import json
import math
import re
import struct
import sys
import types
from pathlib import Path

import pytest
import yaml

from embeddyn.rf import kicad
from embeddyn.rf.board import service as board_service
from embeddyn.rf.design import layout
from embeddyn.rf.design.circuit import Circuit, DesignError

EXAMPLES = Path(kicad.__file__).parent / "design" / "examples"


class V:
    def __init__(self, x, y):
        self.x, self.y = int(x), int(y)

    @staticmethod
    def from_xy(x, y):
        return V(x, y)


class Id:
    def __init__(self, value):
        self.value = value


class Node:
    has_arc, has_point = False, True

    def __init__(self, p):
        self.point = p

    @staticmethod
    def from_point(p):
        return Node(p)


class Line(list):
    closed = False


class Poly:
    def __init__(self, points=()):
        self.outline, self.holes = Line(Node(p) for p in points), []


class Net:
    def __init__(self, proto=None, name=None):
        self.name = name


class Item:
    count = 0

    def __init__(self, **k):
        Item.count += 1
        self.id, self.net = Id(f"id{Item.count}"), Net(name="")
        self.__dict__.update(k)


class Track(Item):
    pass


class ArcTrack(Item):
    pass


class Via(Item):
    pass


class Pad(Item):
    pass


class Zone(Item):
    pass


class FootprintInstance(Item):
    pass


class BoardPolygon(Item):
    def __init__(self, **k):
        super().__init__(**k)
        self.polygons = []
        self.layer = 0
        self.attributes = types.SimpleNamespace(fill=types.SimpleNamespace(filled=False), stroke=types.SimpleNamespace(width=1))


LAYER = type("BoardLayer", (), {"BL_F_Cu": 3, "BL_B_Cu": 34, "BL_F_Mask": 42, **{f"BL_In{i}_Cu": 3 + i for i in range(1, 31)}})
MM = 1_000_000


class Board:
    name = "radio.kicad_pcb"

    def __init__(self):
        self.items, self.chosen, self.log = [], [], []
        self.pads, self.feet, self.nets = [], [], ["GND", "in"]

    def get_selection(self, types=None):
        return self.chosen

    def get_pads(self):
        return self.pads

    def get_footprints(self):
        return self.feet

    def get_nets(self):
        return [Net(name=n) for n in self.nets]

    def get_shapes(self):
        return [i for i in self.items if isinstance(i, BoardPolygon)]

    def get_tracks(self):
        return [i for i in self.items if isinstance(i, (Track, ArcTrack))]

    def get_zones(self):
        return [i for i in self.items if isinstance(i, Zone)]

    def get_vias(self):
        return [i for i in self.items if isinstance(i, Via)]

    def get_pad_shapes_as_polygons(self, pads, layer):
        return [Poly([V(p.position.x + a * p.size[0] * MM / 2, p.position.y + b * p.size[1] * MM / 2) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]) if layer == 3 else None for p in pads]

    def get_stackup(self):
        ns = types.SimpleNamespace
        plastic = lambda h: ns(layer=1, enabled=True, thickness=int(h * MM), dielectric=ns(layers=[ns(thickness=int(h * MM), epsilon_r=3.66, loss_tangent=0.004)]))      # noqa: E731
        copper = lambda k: ns(layer=k, enabled=True, thickness=35000, dielectric=None)                      # noqa: E731
        return ns(layers=[ns(layer=42, enabled=True, thickness=10000, dielectric=None), copper(3), plastic(0.508), copper(4), plastic(0.7), copper(34)])

    def begin_commit(self):
        return "commit"

    def push_commit(self, commit, message=""):
        self.log.append(message)

    def drop_commit(self, commit):
        self.log.append("dropped")

    def create_items(self, items):
        self.items += items
        return list(items)

    def remove_items(self, items):
        self.items = [i for i in self.items if i not in items]

    def clear_selection(self):
        self.chosen = []

    def add_to_selection(self, items):
        self.chosen += items


@pytest.fixture
def plugin(monkeypatch, tmp_path):
    """The plugin's modules, with kipy replaced and the Lab answered from this process."""
    monkeypatch.setenv("EMBEDDYN_RF_DIR", str(tmp_path / "rf"))
    board = Board()
    kipy = types.ModuleType("kipy")
    kipy.KiCad = lambda **k: types.SimpleNamespace(get_board=lambda: board)
    errors, kinds, geometry = types.ModuleType("kipy.errors"), types.ModuleType("kipy.board_types"), types.ModuleType("kipy.geometry")
    errors.ApiError, errors.ConnectionError = type("ApiError", (Exception,), {}), type("Lost", (Exception,), {})
    for c in (Track, ArcTrack, Via, Pad, Zone, FootprintInstance, BoardPolygon, Net):
        setattr(kinds, c.__name__, c)
    kinds.BoardLayer = LAYER
    geometry.Vector2, geometry.PolyLineNode, geometry.PolygonWithHoles = V, Node, Poly
    for m in (kipy, errors, kinds, geometry):
        monkeypatch.setitem(sys.modules, m.__name__, m)
    monkeypatch.syspath_prepend(str(kicad.PLUGIN))
    names = ("lab", "copper", "place", "study", "edit", "check")
    for n in names:
        sys.modules.pop(n, None)
    mods = types.SimpleNamespace(**{n: importlib.import_module(n) for n in names}, board=board, shown=[])
    monkeypatch.setattr(mods.lab, "find", lambda: "http://lab/")
    monkeypatch.setattr(mods.lab, "show", lambda url, query: mods.shown.append(query))
    monkeypatch.setattr(mods.lab, "call", lambda url, path, body=None: json.loads(json.dumps({"rfkicad/layout": lambda b: kicad.layout(), "rfkicad/placed": kicad.placed, "rfboard/act": lambda b: board_service.plain(board_service.act(b["what"], b))}[path](body))))
    yield mods
    for n in names:
        sys.modules.pop(n, None)


def example(name):
    return {**yaml.safe_load((EXAMPLES / f"{name}.rf.yaml").read_text(encoding="utf-8")), "id": name}


def corner(poly):
    return [(n.point.x / MM, -n.point.y / MM) for n in poly.polygons[0].outline]


def test_the_plugin_declares_what_kicad_asks_for():
    d = json.loads((kicad.PLUGIN / "plugin.json").read_text(encoding="utf-8"))
    assert re.fullmatch(r"[a-zA-Z][-_a-zA-Z0-9.]{0,98}[a-zA-Z0-9]", d["identifier"]) and d["runtime"]["type"] == "python"
    assert len({a["identifier"] for a in d["actions"]}) == len(d["actions"])
    for a in d["actions"]:
        assert {"identifier", "name", "description", "entrypoint"} <= set(a) and a["scopes"] == ["pcb"]
        assert (kicad.PLUGIN / a["entrypoint"]).is_file()
        for icon in (*a["icons-light"], *a["icons-dark"]):
            raw = (kicad.PLUGIN / icon).read_bytes()
            assert raw[:4] == b"\x89PNG" and struct.unpack(">II", raw[16:24])[0] in (24, 48)
    assert "kicad-python" in (kicad.PLUGIN / "requirements.txt").read_text()


def test_a_layout_lands_on_the_board_and_follows_when_it_is_placed_again(plugin):
    assert "No layout" in plugin.place.main() and plugin.shown == ["rf=design&tab=layout"]
    doc = example("stub_bandstop")
    kicad.send(doc)
    said = plugin.place.main()
    shape = layout.build(Circuit(doc))
    board = plugin.board
    assert "placed" in said and len(board.items) == len(shape["shapes"]) + len(shape["vias"])
    first = [tuple(v * 1e3 for v in p) for p in shape["shapes"][0]["points"]]
    x, y = 100 - shape["ports"][0]["x"] * 1e3, -100 - shape["ports"][0]["y"] * 1e3
    assert corner(board.items[0])[2] == pytest.approx((first[2][0] + x, first[2][1] + y), abs=2e-6)
    assert all(i.layer == 3 and i.attributes.fill.filled for i in board.items if isinstance(i, BoardPolygon))
    # moved and turned by hand, then changed in the Lab: the new copper lies where the old one was
    turn = lambda p: V(p.y + 7 * MM, -p.x + 3 * MM)                                            # noqa: E731  a quarter turn and a shift
    for i in board.items:
        for n in i.polygons[0].outline:
            n.point = turn(n.point)
    want = corner(board.items[1])
    old = {i.id.value for i in board.items}
    doc["parts"][-1] = {**doc["parts"][-1], "l": "15mm"}
    kicad.send(doc)
    assert "up to date" in plugin.place.main()
    assert not old & {i.id.value for i in board.items}
    assert corner(board.items[1]) == [pytest.approx(p, abs=1e-4) for p in want]
    count = len(board.items)
    board.items.pop(0)                                                                                # the first piece is gone, another design came between
    kicad.send(example("lowpass_1ghz"))
    kicad.send(doc)
    assert "up to date" in plugin.place.main() and len(board.items) == count
    assert corner(board.items[1]) == [pytest.approx(p, abs=1e-4) for p in want]
    board.items[0].layer = 34
    with pytest.raises(plugin.lab.LabError, match="flipped"):
        plugin.place.main()


def test_soldered_parts_get_mask_openings_and_vias_the_ground_net(plugin):
    kicad.send(example("lowpass_1ghz"))
    plugin.place.main()
    layers = [i.layer for i in plugin.board.items if isinstance(i, BoardPolygon)]
    assert layers.count(42) == 14 and layers.count(3) == 14 + 6                       # strips between the pads stay under the mask
    vias = [i for i in plugin.board.items if isinstance(i, Via)]
    assert len(vias) == 3 and all(v.net.name == "GND" and v.diameter > v.drill_diameter > 0 for v in vias)
    assert any(i.net.name == "in" for i in plugin.board.items if isinstance(i, BoardPolygon))


def line_board(board, part=False):
    t = lambda a, b: Track(start=V(a[0] * MM, a[1] * MM), end=V(b[0] * MM, b[1] * MM), width=int(1.08 * MM), layer=3, net=Net(name="rf"))      # noqa: E731
    pad = lambda x, y, net, foot="": Pad(position=V(x * MM, y * MM), size=(1.08, 1.08), number="1", net=Net(name=net), proto=types.SimpleNamespace(parent=Id(foot)))    # noqa: E731
    text = lambda s: types.SimpleNamespace(text=types.SimpleNamespace(value=s))                 # noqa: E731
    board.pads = [pad(10, 10, "rf"), pad(30, 20, "rf")]
    tracks = [t((10, 10), (20, 10)), t((30, 10), (20, 10)), t((30, 10), (30, 20))]
    board.chosen = [*tracks, *board.pads]
    if part:
        foot = FootprintInstance(reference_field=text("C7"), value_field=text("3p3"), definition=types.SimpleNamespace(pads=[]))
        extra = [pad(20, 13, "rf", foot.id.value), pad(20, 15, "GND", foot.id.value)]
        board.pads += extra
        board.feet = [foot]
        board.chosen.append(foot)


def test_selected_tracks_and_pads_become_a_study(plugin):
    line_board(plugin.board, part=True)
    data = json.loads(json.dumps(plugin.copper.read(plugin.board, plugin.board.chosen)))
    assert [round(r.get("h", r.get("t")), 3) for r in data["stackup"]] == [0.035, 0.508, 0.035, 0.7, 0.035]
    m = kicad.board_model(data)
    assert m["h"] == pytest.approx(0.508e-3) and m["dielectric"]["board"]["er"] == pytest.approx(3.66)
    assert len(m["prisms"]) == 1 and len(m["boxes"]) == 2 + 4                                   # one bent strip, four pads, board and ground
    assert len(m["ports"]) == 2 and m["lumped"][0]["name"] == "C7" and m["lumped"][0]["capacitance_f"] == pytest.approx(3.3e-12)
    a, b = m["lumped"][0]["from"], m["lumped"][0]["to"]
    assert math.dist(a, b) == pytest.approx((2 - 1.08) * 1e-3, rel=1e-6) and b[1] < a[1]          # KiCad's y points down
    assert any(n.startswith("via_pad") for n, *_ in m["vias"])
    x = [p[0] for p in m["prisms"][0][1]]
    assert max(x) - min(x) == pytest.approx((20 + 1.08 / 2) * 1e-3, rel=1e-6)


def test_loose_ends_are_ports_and_nothing_selected_is_said(plugin):
    line_board(plugin.board)
    plugin.board.chosen = [i for i in plugin.board.chosen if isinstance(i, Track)]
    m = kicad.board_model(plugin.copper.read(plugin.board, plugin.board.chosen))
    assert len(m["ports"]) == 2 and any("loose ends" in n for n in m["notes"])
    plugin.board.chosen = []
    with pytest.raises(plugin.lab.LabError, match="Select the tracks"):
        plugin.study.main()
    with pytest.raises(DesignError, match="no copper"):
        kicad.board_model({})


def test_an_arc_keeps_its_radius_and_goes_the_right_way(plugin):
    points = plugin.copper.arc([1.0, 0.0], [math.sqrt(0.5), -math.sqrt(0.5)], [0.0, -1.0])
    assert all(math.hypot(*p) == pytest.approx(1, abs=1e-5) for p in points) and all(y <= 0 for _, y in points) and len(points) == 7


@pytest.mark.parametrize("ref, text, want", [("R1", "4k7", 4700), ("R2", "0R", 1e-3), ("R3", "49.9", 49.9), ("C1", "100n", 1e-7), ("C2", "1.5pF", 1.5e-12), ("C3", "2p2", 2.2e-12),
                                              ("L1", "3n3", 3.3e-9), ("L2", "10nH", 1e-8), ("C4", "100nF/16V", 1e-7), ("U1", "3", None), ("C5", "DNP", None)])
def test_part_values_as_they_stand_in_schematics(ref, text, want):
    part = kicad._part(ref, text)
    assert part is None if want is None else list(part.values())[0] == pytest.approx(want)


def test_the_plugin_is_copied_to_kicads_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("KICAD_DOCUMENTS_HOME", str(tmp_path))
    (tmp_path / "8.0").mkdir()
    (tmp_path / "10.0").mkdir()
    assert [v["version"] for v in kicad.status()["versions"]] == ["10.0"]
    row = kicad.install("10.0")["versions"][0]
    assert row["installed"] and row["current"] and (tmp_path / "10.0" / "plugins" / "embeddyn_rf" / "plugin.json").is_file()
    assert json.loads((Path(row["folder"]) / "settings.json").read_text())["start"][0] == sys.executable
    with pytest.raises(ValueError):
        kicad.install("../..")


def test_the_whole_board_is_checked_in_the_lab(plugin):
    b, ns = plugin.board, types.SimpleNamespace
    at = lambda x, y: V(x * MM, y * MM)                                                              # noqa: E731
    b.items = [Track(net=Net(name="USB_D+"), layer=3, width=int(0.6 * MM), start=at(0, 0), end=at(20, 0)), Track(net=Net(name="USB_D-"), layer=3, width=int(0.6 * MM), start=at(0, 1), end=at(20, 1)),
               Zone(net=Net(name="GND"), filled_polygons={4: [Poly([at(-5, -5), at(25, -5), at(25, 6), at(-5, 6)])]}),
               Via(net=Net(name="GND"), position=at(10, 4), diameter=int(0.5 * MM), drill_diameter=int(0.25 * MM), padstack=ns(drill=ns(start_layer=3, end_layer=4)))]
    foot = lambda ref, x: FootprintInstance(definition=ns(pads=[], id=ns(name="USB_C")), reference_field=ns(text=ns(value=ref)), value_field=ns(text=ns(value="X")), position=at(x, 0))      # noqa: E731
    b.feet = [foot("J1", 0), foot("U1", 20)]
    for f, x in zip(b.feet, (0, 20)):
        for n, name in enumerate(("USB_D+", "USB_D-")):
            p = Pad(net=Net(name=name), number=str(n + 1), position=at(x, n), size=(0.6, 0.6), proto=ns())
            b.pads.append(p)
            f.definition.pads.append(p)
    said = plugin.check.main()
    assert "radio" in said and plugin.shown == ["rf=board&board=live"]
    got = board_service.act("open", {"path": "live"})
    pair = next(s for s in got["signals"] if s["id"] == "USB_D+")
    assert pair["mate"] == "USB_D-" and pair["length"] == pytest.approx(20, abs=0.01) and pair["rule"]["id"] == "usb2" and {pair["from"], pair["to"]} == {"J1.1", "U1.1"} and pair["z"] > 60
    assert got["copper"] == ["F.Cu", "In1.Cu", "B.Cu"] and board_service._open["live"]["analysis"].board.vias[0]["bottom"] == "In1.Cu"
