"""`embeddyn mechatronics sensor new|try|add`: the skeleton, the work folder and putting it into the trees.

The trees are copies in tmp_path; the bench run (`try`) is opt-in: set RENODE_BIN (a Renode with embeddyn's sensor models) and
have arm-none-eabi-gcc for examples/mechatronics/sensors.
"""
from __future__ import annotations

import os
import runpy
import shutil
from pathlib import Path

import pytest

from embeddyn.mechatronics import sensorkit
from embeddyn.mechatronics.boardkit import sensors
from embeddyn.mechatronics.sensor_bench import Case

CHANNELS = [sensorkit.channel("temperature:degC:-40:125"), sensorkit.channel("humidity:%RH:0:100")]


def test_channels_and_names() -> None:
    c = sensorkit.channel("acceleration_x:g:-16:16")
    assert (c.name, c.unit, c.low, c.high, c.member) == ("acceleration_x", "g", -16.0, 16.0, "AccelerationX")
    assert sensorkit.identifier("bmp-390") == "BMP390"
    for wrong in ("temperature:degC:-40", "Temperature:degC:0:1", "t:degC:5:1", "t:degC:a:1"):
        with pytest.raises(sensorkit.SensorKitError):
            sensorkit.channel(wrong)
    with pytest.raises(sensorkit.SensorKitError):
        sensorkit.identifier("9AB")


def test_new_writes_a_consistent_skeleton(tmp_path: Path) -> None:
    written = sensorkit.new("ZZT100", CHANNELS, tmp_path / "work", address=0x44, maker="Example")
    assert [p.name for p in written] == ["ZZT100.cs", "zzt100.c", "cases.py"]
    model, driver = written[0].read_text(), written[1].read_text()
    assert '[Chip("ZZT100", 0x44)]' in model and "public class ZZT100 : RegisterChip" in model
    assert '[Measures("degC", -40.0, 125.0)] public double Temperature' in model
    assert 'SENSOR_CHANNELS({"temperature", "degC"}, {"humidity", "%RH"})' in driver and ".address_u8 = 0x44" in driver
    assert sensorkit.driver_names(tmp_path / "work") == ["zzt100"]
    assert sensorkit.marks(tmp_path / "work")                  # the skeleton is not the part
    rows = sensors.generate(None, [written[0]])
    assert rows[0]["chip"] == "ZZT100" and rows[0]["address"] == 0x44
    with pytest.raises(sensorkit.SensorKitError, match="exists"):
        sensorkit.new("ZZT100", CHANNELS, tmp_path / "work", address=0x44)


def test_new_word_and_spi(tmp_path: Path) -> None:
    word = sensorkit.new("ZZW", CHANNELS[:1], tmp_path / "w", address=0x48, kind="word")
    assert ": WordChip" in word[0].read_text() and ".at_u8 = 1" in word[1].read_text()
    spi = sensorkit.new("ZZS", CHANNELS[:1], tmp_path / "s", bus="spi")
    assert '[Chip("ZZS", 0)]' in spi[0].read_text() and "SENSOR_READ(2, 0x80)" in spi[1].read_text()
    for wrong in ({"bus": "can"}, {"kind": "fifo"}, {"address": 0x80}):
        with pytest.raises(sensorkit.SensorKitError):
            sensorkit.new("ZZX", CHANNELS, tmp_path / "x", **{"address": 0x40, **wrong})


def _trees(tmp_path: Path) -> tuple[Path, Path, Path]:
    """A Renode tree, a sensor module and sensor_cases.py to add to."""
    tree = tmp_path / "renode"
    for name in ("Sensors", "Parts"):
        (tree / sensorkit._MODELS / name).mkdir(parents=True)
    (tree / sensorkit._MODELS / "Sensors" / "Old.cs").write_text(
        'namespace Antmicro.Renode.Peripherals.Sensors\n{\n    [Chip("OLD", 0x10)]\n    public class OLD : RegisterChip\n    {\n'
        '        [Measures("degC", 0, 1)] public double Temperature { get; set; }\n    }\n}\n')
    module = tmp_path / "sensor"
    (module / "src" / "chips").mkdir(parents=True)
    (module / "inc").mkdir()
    shutil.copy(sensorkit.MODULE / "list_chips.py", module)
    (module / "inc" / "sensor_chips.h").write_text("#define SENSOR_CHIP_LIST(X) \\\n    X(old)\n#endif\n")
    (module / "src" / "chips" / "old.c").write_text("const sensor_chip_tst sensor_old_st = {};\n")
    cases = tmp_path / "sensor_cases.py"
    cases.write_text('"""Cases."""\nfrom embeddyn.mechatronics.sensor_bench import Case\n\n_FIRST = {"old": Case(tolerance={"t": 1})}\n\n'
                     "CASES: dict[str, Case] = {**_FIRST}\n")
    return tree, module, cases


def test_add_puts_everything_in_place(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tree, module, cases = _trees(tmp_path)
    monkeypatch.setattr(sensors, "TABLE", tmp_path / "sensors.json")
    work = tmp_path / "zzt_work"
    sensorkit.new("ZZT100", CHANNELS, work, address=0x44)
    (work / "cases.py").write_text('CASES = {"zzt100": Case(tolerance={"humidity": 0.5})}\n')
    with pytest.raises(sensorkit.SensorKitError, match="marks"):
        sensorkit.add(work, tree, module, cases)
    for path in work.glob("*.c*"):
        path.write_text(path.read_text().replace(sensorkit.MARK, "from the data sheet"))
    done = sensorkit.add(work, tree, module, cases)
    assert (tree / sensorkit._MODELS / "Sensors" / "ZZT100.cs").is_file()
    assert (module / "src" / "chips" / "zzt100.c").is_file()
    assert "X(old) X(zzt100)" in (module / "inc" / "sensor_chips.h").read_text()
    merged = runpy.run_path(str(cases), {"Case": Case})["CASES"]
    assert set(merged) == {"old", "zzt100"} and merged["zzt100"].tolerance == {"humidity": 0.5}
    assert any("_ZZT_WORK" in line for line in done)
    assert {row["chip"] for row in __import__("json").loads((tmp_path / "sensors.json").read_text())} == {"OLD", "ZZT100"}
    # a second time: everything is there already
    with pytest.raises(sensorkit.SensorKitError, match="exists"):
        sensorkit.add(work, tree, module, cases)


def test_add_finds_a_class_of_the_same_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tree, module, cases = _trees(tmp_path)
    monkeypatch.setattr(sensors, "TABLE", tmp_path / "sensors.json")
    work = tmp_path / "w"
    sensorkit.new("OLD", CHANNELS[:1], work, address=0x10, family="Again")
    assert any("class OLD is in" in text for text in sensorkit.clashes(work, tree, module))
    assert any("driver old is in" in text for text in sensorkit.clashes(work, tree, module))


def test_parts_namespace_goes_to_parts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tree, module, cases = _trees(tmp_path)
    monkeypatch.setattr(sensors, "TABLE", tmp_path / "sensors.json")
    work = tmp_path / "w"
    written = sensorkit.new("ZZP", CHANNELS[:1], work, address=0x20)
    written[0].write_text(written[0].read_text().replace("Peripherals.Sensors", "Peripherals.Parts"))
    sensorkit.add(work, tree, module, cases, unfinished=True)
    assert (tree / sensorkit._MODELS / "Parts" / "ZZP.cs").is_file()


def test_model_order_puts_bases_first(tmp_path: Path) -> None:
    (tmp_path / "A.cs").write_text("public class Child : Base {}\n")
    (tmp_path / "B.cs").write_text("public abstract class Base : RegisterChip {}\n")
    (tmp_path / "x.c").write_text("")
    assert [p.name for p in sensorkit.work_files(tmp_path)] == ["B.cs", "A.cs", "x.c"]


@pytest.mark.skipif(not os.environ.get("RENODE_BIN") or not shutil.which(os.environ.get("ARM_GCC", "arm-none-eabi-gcc")),
                    reason="set RENODE_BIN (with embeddyn's sensor models) and have arm-none-eabi-gcc")
def test_the_skeleton_passes_the_bench(tmp_path: Path) -> None:
    sensorkit.new("ZZT100", CHANNELS, tmp_path / "w", address=0x44)
    results = sensorkit.trial(tmp_path / "w")
    assert [(r.driver, r.problems) for r in results] == [("zzt100", [])]
    assert [row[0] for row in results[0].rows] == ["temperature", "humidity"]
