"""CAN bridges and chips put on a placed firmware part's buses (attach.py, gui/nodeform.py): described, refused, and run."""
import copy
from pathlib import Path

import pytest

from embeddyn.mechatronics import attach
from embeddyn.mechatronics.boardkit import chips, sensors
from embeddyn.mechatronics.devboards import renode_executable
from embeddyn.mechatronics.gui import nodeform
from embeddyn.mechatronics.gui.document import instance_ports
from embeddyn.mechatronics.gui.parts import instantiate_part

pytestmark = pytest.mark.skipif(chips.platforms_root() is None, reason="no Renode: its platform files describe the chips")
ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples" / "mechatronics"
real = pytest.mark.skipif(renode_executable() is None, reason="no Renode")
F4 = 'mach create "f4"\nmachine LoadPlatformDescription @platforms/cpus/st/stm32f405.repl\n'


def placed(part="devboard_nucleo_l476rg", **options):
    spec = instantiate_part(part, "n1", ROOT, {})["node"]["spec"]
    spec["options"].update(options)
    return {"spec": spec, "root": str(ROOT), "node": "n1"}


def put(body, **more):
    result = nodeform.attach({**body, **more})
    body["spec"]["options"] = result["options"]
    return result


def test_a_can_controller_goes_on_a_bus_and_off_again():
    body = placed()
    before = copy.deepcopy(body["spec"]["options"])
    put(body, add={"kind": "can", "controller": "can1"})
    options = body["spec"]["options"]
    assert options["can"]["publish"] == options["can"]["subscribe"] == "can" and options["can"]["bus"] == "can1Bridge"
    assert {"can:tx", "can:rx"} <= {p["name"] for p in instance_ports(body["spec"], ROOT, {}, [])}
    assert nodeform.look(body)["buses"]["cans"] == [{"at": 0, "controller": "can1"}]
    with pytest.raises(ValueError, match="already"):
        put(body, add={"kind": "can", "controller": "can1"})
    put(body, remove={"can": 0})
    assert body["spec"]["options"] == before


def test_a_chip_with_two_controllers_has_two_buses(tmp_path):
    (tmp_path / "f4.resc").write_text(F4)
    body = placed(script=str(tmp_path / "f4.resc"), machine="f4", inline_bindings=[], uarts=[])
    for controller in ("can1", "can2"):
        put(body, add={"kind": "can", "controller": controller})
    options = body["spec"]["options"]
    assert (options["can"]["publish"], options["can_more"][0]["publish"]) == ("can", "can2")
    assert {"can:tx", "can:rx", "can2:tx", "can2:rx"} == {p["name"] for p in instance_ports(body["spec"], ROOT, {}, [])}
    put(body, remove={"can": 0})                             # the second one takes its place
    assert body["spec"]["options"]["can"]["bus"] == "can2Bridge" and "can_more" not in body["spec"]["options"]


def test_a_board_whose_script_has_a_bridge_uses_it():
    body = placed("devboard_ek_lm3s2965")
    [can] = nodeform.look(body)["buses"]["cans"]
    assert can["controller"]
    put(body, remove={"can": 0})
    put(body, add={"kind": "can", "controller": can["controller"]})
    assert body["spec"]["options"]["can"]["bus"] == "extcan" and "attached" not in body["spec"]["options"]


def test_a_sensor_brings_its_values_as_inputs_that_start_sensibly():
    body = placed()
    made = put(body, add={"kind": "chip", "chip": "BME280", "bus": "i2c1"})
    assert made["signals"]["n1.bme280_temperature"]["initial"] == 22.5
    put(body, add={"kind": "chip", "chip": "MAX6675", "bus": "spi1", "cs": "PA4", "name": "probe"})
    ports = {p["name"]: p["direction"] for p in instance_ports(body["spec"], ROOT, {}, [])}
    assert ports["n1.bme280_humidity"] == ports["n1.probe_temperature"] == "in"
    addresses = [b["address"] for b in body["spec"]["options"]["inline_bindings"] if b.get("of")]
    assert addresses == [attach.FEED_BASE + 4 * k for k in range(4)]
    put(body, remove="bme280")                               # the feed's places close up
    [left] = [b for b in body["spec"]["options"]["inline_bindings"] if b.get("of")]
    assert (left["signal"], left["address"]) == ("n1.probe_temperature", attach.FEED_BASE)
    seen = nodeform.look(body)
    rows = [{**r, "key": k} for k, r in enumerate(seen["rows"])]
    assert nodeform.apply({**body, "rows": rows})["options"] == body["spec"]["options"] and not seen["findings"]


@pytest.mark.parametrize("more, message", [
    ({"chip": "BME280", "bus": "i2c1", "address": "0x90"}, "0x03 to 0x77"), ({"chip": "BME280", "bus": "i2c9"}, "i2c9"),
    ({"chip": "NOPE1", "bus": "i2c1"}, "no model"), ({"chip": "LM75B", "bus": "spi1"}, "not made for SPI"),
    ({"chip": "BME280", "bus": "i2c1", "name": "i2c2"}, "already"), ({"chip": "MAX6675", "bus": "spi1", "cs": "PZ9"}, "PZ9")])
def test_what_does_not_fit_is_refused(more, message):
    with pytest.raises(ValueError, match=message):
        put(placed(), add={"kind": "chip", **more})


def test_two_devices_cannot_have_one_address():
    body = placed("devboard_nucleo_l476rg_iks01a2")
    assert {(d["bus"], d["address"]) for d in nodeform.look(body)["buses"]["board"]} >= {("i2c1", 0x5D), ("i2c1", 0x5F)}
    with pytest.raises(ValueError, match="0x5F"):
        put(body, add={"kind": "chip", "chip": "HTS221", "bus": "i2c1"})


def test_every_chip_of_the_table_can_be_described():
    script = attach.script_of(EXAMPLES / "renode/devboards/nucleo_l476rg.resc")
    for row in sensors.table().values():
        for bus in row["buses"]:
            item = {"kind": "chip", "name": "x1", "chip": row["chip"], **({"bus": "i2c1", "address": row["address"] or 0x48} if bus == "i2c" else {"bus": "spi1", "cs": "PA4"})}
            made = attach.build([item], script)
            assert f"x1: {row['model']} @ " in made["text"] and len(made["values"]) == len(row["values"]), row["chip"]


def run(options, inputs, seconds, change=None):
    from embeddyn.mechatronics.adapters.renode import RenodeAdapter, _free_port
    resolve = lambda key: str((ROOT / options[key]).resolve())                      # noqa: E731
    adapter = RenodeAdapter(port=_free_port(), machine=options["machine"], launch=True, script=resolve("script"), firmware=resolve("firmware"),
                            **{k: options[k] for k in ("inline_bindings", "uarts", "can", "can_more", "attached", "variables") if k in options})
    events = []
    try:
        adapter.start(inputs)
        for k in range(round(seconds / 0.1)):
            if change and k == round(seconds / 0.2):
                inputs = {**inputs, **change}
            events += adapter.step(k * 0.1, 0.1, inputs).diagnostics.get("events", [])
        return events
    finally:
        adapter.stop()


@real
@pytest.mark.skipif(not (EXAMPLES / "firmware/canopen-pump-l476.elf").exists(), reason="build it: make -C examples/mechatronics/firmware")
def test_the_frames_of_the_firmware_reach_the_bus_and_come_back():
    from types import SimpleNamespace
    from embeddyn.mechatronics.adapters.renode import RenodeAdapter
    body = placed(firmware=str(EXAMPLES / "firmware/canopen-pump-l476.elf"))
    put(body, add={"kind": "can", "controller": "can1"})
    step, sent = RenodeAdapter.step, []

    def asking(self, now, size, inputs):                     # NMT start for every node, once it runs: its heartbeat says operational
        if round(now / 0.1) == 5:
            self.receive_events([SimpleNamespace(topic="can", payload={"id": 0, "data": "0100", "src": "other"})])
            sent.append(now)
        return step(self, now, size, inputs)
    RenodeAdapter.step = asking
    try:
        events = [e for e in run(body["spec"]["options"], {}, 3) if e["topic"] == "can"]
    finally:
        RenodeAdapter.step = step
    assert events[0]["payload"]["id"] == 0x705 and events[0]["payload"]["data"] == "00" and sent
    assert len(events) > 1, "the node did not answer"


@real
def test_the_firmware_reads_the_attached_sensors():
    body = placed(firmware=str(EXAMPLES / "firmware/devboards/bin/nucleo_l476rg_iks01a2.elf"))
    inputs = {}
    for name, chip, address in (("imu", "LSM6DSL", "0x6B"), ("acc", "LSM303AGR_Accelerometer", "0x19"), ("mag", "LSM303AGR_Magnetic", "0x1E"),
                                ("hum", "HTS221", "0x5F"), ("baro", "LPS22HB", "0x5D")):
        made = put(body, add={"kind": "chip", "name": name, "chip": chip, "bus": "i2c1", "address": address})
        inputs.update({k: v["initial"] for k, v in made["signals"].items()})
    events = run(body["spec"]["options"], {**inputs, "n1.hum_temperature": 21.0}, 3, {"n1.hum_temperature": 61.0})
    text = "\n".join(str(e["payload"]) for e in events)
    assert "no " not in text.split("blink", 1)[1], text
    assert "P 1013." in text, text                           # it measures once a second: 0 before the first
    assert "21." in text and ("61." in text or "60.9" in text), text


@real
@pytest.mark.skipif(not (EXAMPLES / "firmware/buses-f405.elf").exists(), reason="build it: make -C examples/mechatronics/firmware")
def test_two_can_buses_stay_apart_and_a_chip_on_spi_is_read(tmp_path):
    from types import SimpleNamespace
    from embeddyn.mechatronics.adapters.renode import RenodeAdapter
    (tmp_path / "f4.resc").write_text(F4 + "sysbus LoadELF $bin\n")
    body = placed(script=str(tmp_path / "f4.resc"), machine="f4", inline_bindings=[], uarts=[{"name": "console", "peripheral": "sysbus.usart2"}],
                  firmware=str(EXAMPLES / "firmware/buses-f405.elf"))
    for more in ({"kind": "can", "controller": "can1"}, {"kind": "can", "controller": "can2"},
                 {"kind": "chip", "chip": "MAX6675", "bus": "spi1", "cs": "PA4", "name": "probe"}):
        put(body, add=more)
    step = RenodeAdapter.step

    def asking(self, now, size, inputs):                     # one frame on each bus
        if round(now / 0.1) == 5:
            self.receive_events([SimpleNamespace(topic=t, payload={"id": i, "data": d, "src": "other"}) for t, i, d in (("can", 0x321, "AA"), ("can2", 0x322, "BB"))])
        return step(self, now, size, inputs)
    RenodeAdapter.step = asking
    try:
        events = run(body["spec"]["options"], {"n1.probe_temperature": 100.0}, 3, {"n1.probe_temperature": 250.0})
    finally:
        RenodeAdapter.step = step
    sent = {topic: {e["payload"]["id"] for e in events if e["topic"] == topic} for topic in ("can", "can2")}
    assert sent == {"can": {0x101}, "can2": {0x202}}
    text = "\n".join(str(e["payload"]) for e in events if not e["topic"].startswith("can"))
    assert "can1 got 321 AA" in text and "can2 got 322 BB" in text and "got 322 AA" not in text, text
    assert "probe 100 C" in text and "probe 250 C" in text, text


def test_a_chip_does_not_have_the_can_of_its_larger_relative():
    assert chips.load("cpus/st/stm32f411").names("can") == [] and chips.load("cpus/st/stm32f405").names("can") == ["can1", "can2"]
    with pytest.raises(ValueError, match="has none|no CAN"):
        put(placed("devboard_motion_panel"), add={"kind": "can", "controller": "can1"})


def test_a_dspic_has_can_not_a_dozen_spis():
    chip = chips.load("cpus/microchip/dspic30f5011")
    assert chip.names("can") == ["can1", "can2"] and chip.names("spi") == ["spi1", "spi2"]
