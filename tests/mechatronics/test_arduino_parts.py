"""The Arduino bench: the parts table, its catalog asset, shapes, Webots PROTOs and the Lab's API and page."""
from __future__ import annotations

import functools
import json
import os
import re
import shutil
import subprocess
import threading
import urllib.request
from pathlib import Path

import pytest

from embeddyn.mechatronics import arduino_parts as ap

ROOT = Path(__file__).resolve().parents[2]


def test_the_table_covers_the_bench_and_ids_are_unique():
    parts = ap.parts()
    ids = [p["id"] for p in parts]
    assert len(ids) == len(set(ids)) and all(re.fullmatch(r"[a-z0-9-]+", i) for i in ids)
    kinds = {kind: sum(p["kind"] == kind for p in parts) for kind in ("devboard", "sensor", "display", "actuator")}
    assert kinds["devboard"] >= 50 and kinds["sensor"] >= 80 and kinds["display"] >= 35 and kinds["actuator"] >= 45
    for wanted in ("arduino-uno-r3", "arduino-mega-2560", "arduino-nano", "esp32-devkit-v1", "hc-sr04", "dht22",
                   "mpu6050-gy521", "lcd-1602-i2c", "oled-096-ssd1306", "servo-sg90", "stepper-28byj48", "relay-1ch"):
        assert wanted in ap.BY_ID


def test_the_asset_is_current_and_does_not_overwrite_the_emulated_parts():
    assert ap.ASSET.read_text(encoding="utf-8") == ap.asset_text(), "run `python -m embeddyn.mechatronics.arduino_parts write`"
    import csv
    with (ap.ASSET.parent / "components.csv").open(encoding="utf-8") as handle:
        old = {(row["kind"], row["id"]) for row in csv.DictReader(handle)}
    assert not [(item["kind"], item["id"]) for item in ap.catalog_items() if (item["kind"], item["id"]) in old]


def test_every_shape_is_drawable():
    for part in ap.parts():
        prims = ap.shape(part)
        assert prims, part["id"]
        for prim in prims:
            assert prim["t"] in ("box", "cyl") and re.fullmatch(r"#[0-9a-fA-F]{6}", prim["c"]), part["id"]
            assert len(prim["s"]) == 3 and all(v > 0 for v in prim["s"]), (part["id"], prim)
        low, high = ap.bounds(prims)
        size = [high[i] - low[i] for i in range(3)]
        assert 2 <= max(size) <= 320, (part["id"], size)           # millimetres: a bench part, not a typo


def test_backends_point_at_things_that_exist():
    from embeddyn.mechatronics import devboards
    for part in ap.parts():
        if part.get("lab_board"):
            assert part["lab_board"] in devboards.BY_ID and ap.tier(part) == "lab_devboard"
    items = {item["id"]: item for item in ap.catalog_items()}
    assert items["hc-sr04"]["class"] == "Antmicro.Renode.Peripherals.Parts.HCSR04" and items["hc-sr04"]["tier"] == "driver_compatible"
    assert items["bmp180-breakout"]["tier"] == "shape_only" and items["bmp180-breakout"]["class"] == ""
    assert items["servo-sg90"]["metadata"]["webots"]["device"] == "RotationalMotor"
    parts_dir = ROOT / "externals" / "renode" / "src" / "Infrastructure" / "src" / "Emulator" / "Peripherals" / "Peripherals" / "Parts"
    if parts_dir.is_dir():                                         # the Renode tree is a submodule: check when it is there
        @functools.cache
        def classes(folder):
            source = "".join(path.read_text(encoding="utf-8", errors="ignore") for path in (parts_dir.parent / folder).glob("*.cs"))
            return set(re.findall(r"public (?:sealed |abstract )?class (\w+)", source))
        named = {p["renode_class"] for p in ap.parts() if p.get("renode_class")}           # "X" is Parts.X, else "Folder.X"
        assert not sorted(n for n in named if n.split(".")[-1] not in classes(n.split(".")[0] if "." in n else "Parts"))


def test_display_panels_are_dot_exact():
    """Every dot-matrix display says what its glass is, and the screen of its shape is exactly that glass."""
    displays = [p for p in ap.parts() if p["kind"] == "display"]
    without = {p["id"] for p in displays if p["id"] not in ap.PANELS and p["id"] not in ap.CHAINS}
    assert without == {"tm1637-4digit", "seven-segment-1digit", "ht16k33-backpack", "led-5mm-red", "led-5mm-green", "led-5mm-blue",
                       "led-5mm-yellow", "led-5mm-white", "led-rgb-5mm", "led-bar-10", "traffic-light-module",
                       "tm1638-led-key", "ht1621-lcd-6digit",
                       "tm1640-16digit", "tm1650-4digit-keys", "tm1621-lcd-6digit"}      # segments and single LEDs
    for part_id in ap.PANELS:
        glass, prims = ap.panel(part_id), ap.shape(part_id)
        (w, h), (aw, ah), u, v, origin = glass["pixels"], glass["active_mm"], glass["u"], glass["v"], glass["origin"]
        assert glass["pitch_mm"] == [round(aw / w, 4), round(ah / h, 4)]
        assert 0.6 < glass["pitch_mm"][0] / glass["pitch_mm"][1] < 1.6, part_id                 # dots are close to square
        screen = [p for p in prims if p.get("scr")]
        assert len(screen) == 1, part_id
        # u x v points into the glass (columns to the right, rows down, seen from the front): a turn, never a mirror
        assert u[0] * v[2] - u[2] * v[0] == 1 and u[0] * v[0] + u[2] * v[2] == 0, part_id
        # the four corners of the dot matrix are the four corners of the screen primitive
        sx, _, sz = screen[0]["s"]
        cx, _, cz = screen[0]["p"]
        corners = {(round(origin[0] + u[0] * a + v[0] * b, 2), round(origin[2] + u[2] * a + v[2] * b, 2)) for a in (0, aw) for b in (0, ah)}
        assert corners == {(round(cx + i * sx / 2, 2), round(cz + j * sz / 2, 2)) for i in (-1, 1) for j in (-1, 1)}, part_id
        low, high = ap.bounds([p for p in prims if not p.get("scr")])
        assert low[0] - 0.01 <= cx - sx / 2 and cx + sx / 2 <= high[0] + 0.01 and low[2] - 0.01 <= cz - sz / 2 and cz + sz / 2 <= high[2] + 0.01, part_id
        assert glass["ram"][0] * glass["ram"][1] >= 1 and glass["ram_offset"][0] + (w if "x 4" not in glass["controller"] and not glass.get("cells") and glass["controller"] != "ST7920" else 0) <= max(glass["ram"]), part_id
    oled, tft, lcd = ap.panel("oled-096-ssd1306"), ap.panel("tft-24-ili9341"), ap.panel("lcd-2004")
    assert oled["pixels"] == [128, 64] and oled["u"] == [1, 0, 0] and oled["frames"] == "SSD1306"
    assert tft["pixels"] == [240, 320] and tft["u"] == [0, 0, 1] and tft["v"] == [-1, 0, 0]      # portrait glass on a landscape board
    assert ap.panel("oled-13-sh1106")["ram_offset"] == [2, 0] and ap.panel("tft-18-st7735")["ram_offset"] == [2, 1]
    assert lcd["pixels"] == [119, 35] and lcd["cells"] == {"cols": 20, "rows": 4, "dots": [5, 8]}
    items = {item["id"]: item for item in ap.catalog_items()}
    assert items["tft-24-ili9341"]["class"] == "Antmicro.Renode.Peripherals.Video.ILI9341"
    assert items["tft-24-ili9341"]["metadata"]["webots"] == {"device": "Display", "width": 240, "height": 320}
    assert items["neopixel-ring-16"]["metadata"]["chain"] == {"leds": 16, "frames": "WS2812"}
    for part_id, count in ap.CHAINS.items():
        assert sorted(p["px"] for p in ap.shape(part_id) if "px" in p) == list(range(count)), part_id
    proto = ap.webots_proto("oled-096-ssd1306")
    assert "Display {" in proto and "width 128\n    height 64" in proto and "texCoord TextureCoordinate" in proto


def test_the_store_loads_the_parts(tmp_path):
    from embeddyn.local.store import LocalStore
    store = LocalStore(tmp_path / "data")
    store.import_bundled_catalogs()
    kinds = store.component_stats()["by_kind"]
    assert kinds["devboard"] == sum(p["kind"] == "devboard" for p in ap.parts())
    found = store.search_components("hc-sr04")
    rows = found["items"] if isinstance(found, dict) else found
    assert any(row.id == "sensor:hc-sr04" and row.metadata["shape"] for row in rows)


def test_protos_name_the_webots_device(tmp_path):
    servo = ap.webots_proto("servo-sg90")
    assert servo.startswith("#VRML_SIM R2023b utf8") and "PROTO EmbeddynServoSg90 [" in servo
    assert "HingeJoint" in servo and 'RotationalMotor { name "servo-sg90"' in servo and "minPosition -1.5708" in servo
    assert "DistanceSensor {" in ap.webots_proto("hc-sr04") and 'type "sonar"' in ap.webots_proto("hc-sr04")
    assert "PositionSensor" in ap.webots_proto("potentiometer-10k") and "RotationalMotor" not in ap.webots_proto("potentiometer-10k")
    assert "  Solid {" in ap.webots_proto("bmp180-breakout")
    world = ap.webots_world(tmp_path / "bench.wbt", ["arduino-uno-r3", "servo-sg90", "hc-sr04"])
    text = world.read_text()
    assert 'EXTERNPROTO "protos/EmbeddynServoSg90.proto"' in text and 'Robot { name "bench"' in text
    assert sorted(p.name for p in (tmp_path / "protos").iterdir()) == ["EmbeddynArduinoUnoR3.proto", "EmbeddynHcSr04.proto", "EmbeddynServoSg90.proto"]
    assert text.count("{") == text.count("}") and all(p.count("{") == p.count("}") for p in map(ap.webots_proto, ap.BY_ID))


@pytest.mark.skipif(not os.environ.get("WEBOTS_HOME"), reason="set WEBOTS_HOME to load the parts in Webots")
def test_webots_loads_every_part_without_complaint(tmp_path):
    world = ap.webots_world(tmp_path / "all.wbt")
    webots = Path(os.environ["WEBOTS_HOME"]) / "webots"
    log = tmp_path / "webots.log"
    with log.open("w") as handle:                                  # the launcher starts webots-bin: stop the whole group
        process = subprocess.Popen([str(webots), "--batch", "--minimize", "--no-rendering", "--mode=fast", "--stdout", "--stderr", str(world)],
                                   stdout=handle, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            process.wait(timeout=40)                               # it keeps running: that is a world that loaded
        except subprocess.TimeoutExpired:
            pass
        finally:
            import signal
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=10)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                pass
    output = log.read_text(errors="replace")
    # a force sensor measures only once the user gives the body physics: Webots says so, and that one notice is expected
    problems = [line for line in output.splitlines() if ("WARNING" in line or "ERROR" in line)
                and ("Embeddyn" in line or "top level" in line or ".proto" in line or ".wbt" in line) and "requires 'physics'" not in line]
    assert not problems, "\n".join(problems[:10])


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_PARTS_DIR", str(tmp_path / "parts"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "studio"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    from embeddyn.mechatronics.gui.server import serve
    server = serve(None, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_the_lab_serves_shapes_protos_and_webots_files(lab, tmp_path):
    with urllib.request.urlopen(lab + "/api/arduino/parts", timeout=30) as response:
        table = json.loads(response.read())
    assert len(table) == len(ap.BY_ID) and table["servo-sg90"]["shape"] and table["servo-sg90"]["size_mm"][0] > 20
    assert table["arduino-uno-r3"]["lab_board"] == "arduino_uno" and "D13" in table["arduino-uno-r3"]["pins"]
    with urllib.request.urlopen(lab + "/api/arduino/proto?id=hc-sr04", timeout=30) as response:
        assert "EmbeddynHcSr04.proto" in response.headers["Content-Disposition"] and b"DistanceSensor" in response.read()
    request = urllib.request.Request(lab + "/api/arduino/webots", data=json.dumps({"ids": ["servo-sg90"], "folder": str(tmp_path / "w")}).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(response.read())
    assert Path(result["world"]).is_file() and (Path(result["protos"]) / "EmbeddynServoSg90.proto").is_file()
    with urllib.request.urlopen(lab + "/api/state", timeout=30) as response:
        library = json.loads(response.read())
    parts = library["parts"] if isinstance(library, dict) else library
    assert any(part["id"] == "scene_part" and part["settings"]["component"] == "servo-sg90" for part in parts)


def test_the_page_has_the_3d_pieces():
    from embeddyn.mechatronics.gui.server import STATIC
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="bb-3d"' in page and 'id="bb-3d-canvas"' in page and 'value="devboard"' in page
    assert "case 'part'" in (STATIC / "scene3d.js").read_text(encoding="utf-8")
    assert "arduino/parts" in (STATIC / "render3d.js").read_text(encoding="utf-8")
    if shutil.which("node"):
        for name in ("render3d.js", "breadboard3d.js", "scene3d.js", "breadboard.js", "studio.js"):
            assert subprocess.run(["node", "--check", str(STATIC / name)], capture_output=True).returncode == 0, name


def test_every_look_of_a_module_can_be_drawn():
    """A piece says what it is; the Lab draws that (detail3d.js). An unknown word would leave a plain box."""
    import re
    from pathlib import Path

    from embeddyn.mechatronics import arduino_parts as ap

    static = Path(ap.__file__).parent / "gui" / "static"
    known = set(re.findall(r"\w+", re.search(r"export const DETAILS = \{(.*?)\};", (static / "detail3d.js").read_text()).group(1))) | {"servo", "-"}
    assert {prim["look"].split(":")[0] for part in ap.parts() for prim in ap.shape(part) if prim.get("look")} - known == set()
