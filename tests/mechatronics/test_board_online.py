"""Dev boards by their name (boardkit/online.py and what it uses), without the internet: a board of a small Zephyr tree."""
from __future__ import annotations

import io
import json
import shutil
import struct

import pytest

from embeddyn.mechatronics.boardkit import chips, documents, formfactors, library, manual, net, online, solid, spec, zephyr
from tests.mechatronics.test_boardkit import tree  # noqa: F401 - the small Renode platform tree

DTS = """
/dts-v1/;
#include <st/f4/stm32f405Xg.dtsi>
#include "demo-common.dtsi"
/ {
	model = "Demo Nucleo";
	chosen { zephyr,console = &usart2; };
};
&i2c1 {
	status = "okay";
	lps22hb@5d { compatible = "st,lps22hb-press"; reg = <0x5d>; };
};
"""
COMMON = """
/ {
	leds {
		compatible = "gpio-leds";
		green_led: led_2 { gpios = <&gpioa 5 GPIO_ACTIVE_HIGH>; label = "User LD2"; };
		far: led_3 { gpios = <&expander 4 GPIO_ACTIVE_HIGH>; label = "User LD3"; };
	};
	gpio_keys {
		compatible = "gpio-keys";
		user_button: button { label = "User"; gpios = <&gpioc 13 GPIO_ACTIVE_LOW>; };
	};
	aliases { led0 = &green_led; sw0 = &user_button; };
};
"""
DOC = """
.. _Nucleo-64 board User Manual:
   https://www.st.com/resource/en/user_manual/demo.pdf

.. _STM32F405 reference manual:
   https://www.st.com/resource/en/reference_manual/rm0090.pdf

`TRACE32 front-end <https://www2.lauterbach.com/pdf/frontend.pdf>`_
"""


@pytest.fixture
def zephyr_tree(tree, monkeypatch):  # noqa: F811
    folder = tree / "zephyr" / "boards" / "st" / "nucleo_demo"
    folder.mkdir(parents=True)
    for name, text in {"nucleo_demo.dts": DTS, "demo-common.dtsi": COMMON, "index.rst": DOC}.items():
        (folder / name).write_text(text, encoding="utf-8")
    entry = zephyr.Entry("nucleo_demo", "Nucleo Demo", "st", ("stm32f405xx",), "boards/st/nucleo_demo", ("nucleo_demo.dts", "demo-common.dtsi", "index.rst"))
    monkeypatch.setattr(zephyr, "_index", lambda: ("0" * 40, (entry,)))
    monkeypatch.setenv("ZEPHYR_BASE", str(tree / "zephyr"))
    monkeypatch.setenv("EMBEDDYN_DATASHEETS_DIR", str(tree / "datasheets"))
    monkeypatch.setenv("EMBEDDYN_CACHE_DIR", str(tree / "cache"))
    monkeypatch.setattr(net, "fetch", lambda url, *a, **k: (_ for _ in ()).throw(net.FetchError(f"{url}: no network in tests")))
    return tree


def test_the_shipped_index_knows_the_common_boards():
    assert len(zephyr.boards()) > 1000
    assert zephyr.find("nucleo_f411re").title == "Nucleo F411RE"
    assert "rpi_pico" in [e.name for e in zephyr.search("pico", 10)]
    assert zephyr.find("no such board") is None


def test_a_board_is_built_from_its_name(zephyr_tree):
    draft, found = online.bring("nucleo_demo", zephyr_tree / "work")
    raw = draft.raw
    assert raw["platform"] == "cpus/st/stm32f405" and raw["console"] == "usart2" and raw["size"] == [70.0, 82.5]
    parts = {p["id"]: p for p in raw["parts"]}
    assert parts["green_led"]["pin"] == "PA5" and parts["user_button"]["pin"] == "PC13" and parts["user_button"].get("active_low", True)
    assert "far" not in parts and any("expander 4" in f["message"] for f in draft.findings)
    assert any(p["kind"] == "sensor" and p["chip"].startswith("LPS22HB") for p in raw["parts"])
    assert all(p.get("at") for p in raw["parts"])
    titles = {d.title: d for d in found}
    assert titles["Nucleo-64 board User Manual"].problem and titles["STM32F405 reference manual"].kind == "reference"
    assert not any("TRACE32" in t for t in titles) and any(d.kind == "chip" for d in found)
    folder, built, problem = online.store(draft)
    assert not problem and not built.errors and spec.read(folder)["documents"]
    assert {b.name for b in built.board.leds} == {"green_led"}


def test_a_board_whose_chip_renode_lacks_is_kept(zephyr_tree, monkeypatch):
    monkeypatch.setattr(chips, "find", lambda name: None)
    draft, _ = online.bring("nucleo_demo", zephyr_tree / "work", fetch=False)
    folder, built, problem = online.store(draft)
    assert built is None and "Renode has no chip" in problem and (folder / spec.FILE).is_file()
    assert online.solid_of(folder)[0]["board"] == [70.0, 82.5]


def test_an_unknown_name_says_what_is_like_it(zephyr_tree):
    with pytest.raises(spec.BoardError, match="nucleo_demo"):
        online.bring("nucleo dem", zephyr_tree / "work")


# --- documents --------------------------------------------------------------------------------------------------------

def test_a_document_is_fetched_once_and_a_refusal_is_respected(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_DATASHEETS_DIR", str(tmp_path))
    asked = []

    def fetch(url, *_, **__):
        asked.append(url)
        if "nordic" in url:
            raise net.FetchError("no", 403)
        return (b"%PDF-1.4\n/Type /Pages /Count 7\n%%EOF", "application/pdf", url) if url.endswith("b.pdf") else (b"<html>nothing</html>", "text/html", url)
    monkeypatch.setattr(net, "fetch", fetch)
    document = documents.Document("chip", "X datasheet", "X", ["https://st.com/a.pdf", "https://st.com/b.pdf"])
    documents.get(document)
    assert document.pages == 7 and documents.inside(document.file).is_file()
    documents.get(documents.Document("chip", "X datasheet", "X", ["https://st.com/b.pdf"]))
    assert asked == ["https://st.com/a.pdf", "https://st.com/b.pdf"]
    refused = documents.get(documents.Document("chip", "N", "N", ["https://docs.nordicsemi.com/1.pdf", "https://docs.nordicsemi.com/2.pdf"]))
    assert "only gives it to a browser (403)" in refused.problem and len(asked) == 3
    with pytest.raises(KeyError):
        documents.inside("/etc/passwd")


def test_only_public_web_addresses_are_fetched():
    for url in ("file:///etc/passwd", "http://127.0.0.1/a.pdf", "http://localhost:8080/a.pdf", "ftp://st.com/a.pdf", "https://user:x@st.com/a.pdf"):
        with pytest.raises(net.FetchError):
            net.check(url)


# --- manuals and formats ----------------------------------------------------------------------------------------------

def _text(x, y, text):
    return f"BT /F 8 Tf {x} {y} Td ({text.replace('(', chr(92) + '(').replace(')', chr(92) + ')')}) Tj ET"


def _pdf(content, sheet=None):
    """A one-page A4 file with these drawing commands, and a picture."""
    out, places = b"%PDF-1.4\n", []
    pixels = b""
    if sheet is not None:
        packed = io.BytesIO()
        sheet.save(packed, "JPEG", quality=95)
        pixels, height = packed.getvalue(), 500 * sheet.height / sheet.width
        content += f"\nq 500 0 0 {height} 45 {740 - height} cm /I Do Q"
    for n, body in enumerate((b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
                              b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F 5 0 R>>%s>>>>" % (b"/XObject<</I 6 0 R>>" if pixels else b""),
                              b"<</Length %d>>stream\n%s\nendstream" % (len(content), content.encode()), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
                              *([b"<</Type/XObject/Subtype/Image/Width %d/Height %d/ColorSpace/DeviceRGB/BitsPerComponent 8/Filter/DCTDecode/Length %d>>stream\n%s\nendstream"
                                 % (*sheet.size, len(pixels), pixels)] if pixels else [])), 1):
        places.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (n, body)
    table = b"".join(b"%010d 00000 n \n" % place for place in places)
    return out + b"xref\n0 %d\n0000000000 65535 f \n%strailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(places) + 1, table, len(places) + 1, len(out))


def test_the_layout_figure_gives_the_places(tmp_path):
    pytest.importorskip("pdfplumber")
    x0, y0, k = 200.0, 400.0, 2.8                          # a board of 70 x 82.5 mm
    draw = [f"{x0} {y0} {70 * k} {82.5 * k} re S", _text(230, 700, "Figure 2. Top layout"), "0.9 0 0.5 RG"]
    for text, x, y, left in (("LD2 (green LED)", 45, 43, False), ("B1 USER button", 24, 29, True), ("B2 RESET button", 44, 60, False), ("CN7 connector", 2, 70, True)):
        px, py = x0 + x * k, y0 + (82.5 - y) * k
        end = x0 - 40 if left else x0 + 70 * k + 40
        draw += [f"{end} {py} m {px} {py} l S", _text(end - 3 - 4.1 * len(text) if left else end + 3, py - 2, text)]
    path = tmp_path / "manual.pdf"
    path.write_bytes(_pdf("\n".join(draw)))
    facts = manual.read(path, (70, 82.5))
    led, button = facts.find(r"^LD2"), facts.find(r"^B1")
    assert (led.x, led.y) == (pytest.approx(45, abs=1.5), pytest.approx(43, abs=1.5))
    assert (button.x, button.y) == (pytest.approx(24, abs=1.5), pytest.approx(29, abs=1.5))
    assert button.way == (pytest.approx(1), pytest.approx(0)) and led.way[0] == pytest.approx(-1)


def test_a_figure_that_is_one_picture_is_read_too(tmp_path):
    pytest.importorskip("pdfplumber")
    image, pen, font = pytest.importorskip("PIL.Image"), pytest.importorskip("PIL.ImageDraw"), pytest.importorskip("PIL.ImageFont")
    if not shutil.which("tesseract"):
        pytest.skip("needs tesseract")
    k, left, top = 8, 560, 60                              # 8 pixels a millimetre
    sheet = image.new("RGB", (1700, 800), "white")
    draw = pen.Draw(sheet)
    draw.rectangle((left, top, left + 70 * k, top + 82.5 * k), fill=(28, 57, 99))
    for text, x, y, at_left in (("LD2 (green LED)", 45, 43, False), ("B1 USER button", 24, 29, True), ("B2 RESET button", 44, 60, False), ("CN7 connector", 8, 70, True)):
        px, py = left + x * k, top + y * k
        size = draw.textlength(text, font=font.load_default(30))
        end = left - 60 if at_left else left + 70 * k + 60
        draw.line((end, py, px, py), fill="black", width=4)
        draw.text((end - 12 - size if at_left else end + 12, py - 18), text, fill="black", font=font.load_default(30))
    (tmp_path / "flat.pdf").write_bytes(_pdf(_text(200, 760, "Figure 2. Top layout"), sheet))
    facts = manual.read(tmp_path / "flat.pdf", (70, 82.5))
    for pattern, x, y in ((r"D2", 45, 43), (r"^B1", 24, 29), (r"^B2", 44, 60)):
        spot = facts.find(pattern)
        assert spot and (spot.x, spot.y) == (pytest.approx(x, abs=2), pytest.approx(y, abs=2)), pattern


def test_names_with_several_arrows_and_function_names_are_matched():
    spots = [manual.Callout("User LEDs (LD1, LD2)", ["LD1", "LD2"], 30, 5), manual.Callout("User LEDs (LD1, LD2)", ["LD1", "LD2"], 20, 5)]
    assert [(c.refs, c.x) for c in manual._shared(spots)] == [(["LD1"], 20), (["LD2"], 30)]
    facts = manual.Facts((70, 70), "", [manual.Callout("Barometer (U7)", ["U7"], 40, 40), manual.Callout("Joystick (B2)", ["B2"], 10, 50, (0.0, -1.0))])
    assert online._spot({"id": "press", "kind": "sensor", "chip": "LPS22HB"}, facts, set()).x == 40
    assert online._spot({"id": "gyro", "kind": "sensor", "chip": "LSM6DSL"}, facts, set()) is None
    middle, up = (online._joystick({"id": f"joy_{w}", "kind": "button"}, facts) for w in ("sel", "up"))
    assert up[0] == middle[0] and up[1] < middle[1]


def test_common_formats_are_known_by_name_or_connector():
    for name, size in {"nucleo_f411re": (70, 82.5), "nucleo_h743zi": (70, 133.35), "nucleo_l432kc": (18.54, 50.29), "rpi_pico": (21, 51), "arduino_uno_r4": (68.6, 53.4)}.items():
        assert formfactors.find(name).size == size, name
    assert formfactors.find("something", "", ("feather_header",)).id == "feather"
    assert formfactors.find("something") is None


def test_a_quarter_turn_moves_the_first_pin():
    header = {"type": "header", "x": 10.0, "y": 5.0, "columns": 4, "rows": 2}
    assert formfactors.quarter(header, 50.0) == {"type": "header", "x": round(50 - 5 - 2.54, 2), "y": 10.0, "columns": 2, "rows": 4}


# --- photo ------------------------------------------------------------------------------------------------------------

def test_the_board_is_cut_out_of_a_catalogue_photo(tmp_path):
    np = pytest.importorskip("numpy")
    image = pytest.importorskip("PIL.Image")
    from embeddyn.mechatronics.boardkit import picture
    noise = np.random.default_rng(1)
    pixels = np.full((600, 800, 3), 255, np.uint8)
    pixels[100:520, 100:456] = (20, 90, 60)                # 70 x 82.5 mm
    for x, y in noise.integers((110, 110), (430, 490), (1500, 2)):
        pixels[y:y + 5, x:x + 5] = noise.integers(0, 255, 3)
    pixels[200:300, 600:700] = (200, 0, 120)               # a logo beside it
    image.fromarray(pixels).save(tmp_path / "shop.png")
    made = picture.cut_out(tmp_path / "shop.png", tmp_path / "cut.jpg", (70, 82.5))
    assert made and made["ratio"] == pytest.approx(70 / 82.5, abs=0.03)
    with image.open(tmp_path / "cut.jpg") as cut:
        assert cut.width / cut.height == pytest.approx(356 / 420, abs=0.03)
    image.fromarray(np.full((300, 300, 3), 255, np.uint8)).save(tmp_path / "empty.png")
    assert picture.cut_out(tmp_path / "empty.png", tmp_path / "none.jpg", (70, 82.5)) is None


# --- 3-D --------------------------------------------------------------------------------------------------------------

PANEL = {"name": "P", "width": 120, "height": 50, "board": [80, 50], "color": "#12513c", "shapes": [
    {"type": "led", "x": 10, "y": 10, "signal": "a", "color": "#ff0000"}, {"type": "text", "x": 1, "y": 1, "text": "flat"},
    {"type": "button", "x": 70, "y": 40, "signal": "b"}, {"type": "servo", "x": 105, "y": 20, "turn": 90, "signal": "c"},
    {"type": "chip", "x": 40, "y": 25, "w": 10, "h": 10, "pins": [16, 16], "pitch": 0.5, "lines": ["X"]}]}


def test_the_model_puts_height_on_the_picture():
    made = solid.model(PANEL)
    live = {p["live"]: p for p in made["shape"] if "live" in p}
    assert made["size"][0::2] == [80.0, 50.0] and set(live) == {0, 2, 3}
    assert live[0]["p"][0] == -30 and live[0]["p"][2] == -15 and live[0]["glow"]            # x to the right, the top edge at the back
    assert live[2]["press"] and live[2]["p"][1] > solid.THICK
    assert live[3]["dial"] and live[3]["o"][0] == pytest.approx(105 - 40 - 23 * 0.12)       # turned a quarter: its hub is to the left
    assert min(p["p"][1] - p["s"][1] / 2 for p in made["shape"]) == pytest.approx(0, abs=1e-6)


def test_the_gltf_file_is_whole(tmp_path):
    photo = None
    try:
        from PIL import Image
        photo = tmp_path / "photo.jpg"
        Image.new("RGB", (80, 50), "red").save(photo)
    except ImportError:
        pass
    data = io.BytesIO(solid.glb(solid.model(PANEL), photo))
    magic, version, length = struct.unpack("<4sII", data.read(12))
    assert (magic, version, length) == (b"glTF", 2, len(data.getvalue()))
    size, kind = struct.unpack("<I4s", data.read(8))
    head = json.loads(data.read(size))
    binary, kind2 = struct.unpack("<I4s", data.read(8))
    assert (kind, kind2) == (b"JSON", b"BIN\0") and binary == head["buffers"][0]["byteLength"] == len(data.read())
    assert all(v["byteOffset"] + v["byteLength"] <= binary for v in head["bufferViews"])
    for primitive in head["meshes"][0]["primitives"]:
        points = head["accessors"][primitive["attributes"]["POSITION"]]
        assert points["max"][0] < 0.2 and head["accessors"][primitive["indices"]]["count"] % 3 == 0
    assert not photo or head["images"][0]["mimeType"] == "image/jpeg"


def test_every_board_with_a_picture_has_a_model(tree):  # noqa: F811
    from embeddyn.mechatronics.board_panels import PANELS
    for panel in PANELS.values():
        assert len(solid.model(panel)["shape"]) > 10
    assert library.listing()
