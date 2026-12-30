"""The trace packets of a real Cortex-M (embeddyn/local/chiptrace.py), and the recorder against a chip that is played."""
from pathlib import Path

import pytest

from embeddyn.local import chiptrace, codeheat, coderuntime

ELF = Path(__file__).resolve().parents[2] / "examples/mechatronics/firmware/rc-servo-l476.elf"
SYNC = bytes(5) + b"\x80"


def stamp(cycles):
    out = [0xC0]
    while True:
        cycles, low = cycles >> 7, cycles & 0x7F
        out.append(low | (0x80 if cycles else 0))
        if not cycles:
            return bytes(out)


def exception(number, what):
    return bytes([0x0E, number & 0xFF, number >> 8 | what << 4])


def pc(address):
    return b"\x17" + address.to_bytes(4, "little")


def test_packets_in_any_pieces():
    stream = (b"\x55" + SYNC + exception(44, 1) + stamp(100) + b"\x01A" + exception(44, 2) + b"\x20" + exception(0, 3) + stamp(300) + pc(0x08000124) + stamp(5)
              + b"\x15\x00" + stamp(1) + b"\x70" + b"\x10" + b"\x8F" + (0x20000010).to_bytes(4, "little") + stamp(2))
    want = [(100, "enter", 44), (102, "exit", 44), (402, "return", 0), (407, "pc", 0x08000124), (408, "sleep", None), (409, "lost", None), (411, "data", (0, 0x20000010))]
    for piece in (len(stream), 1, 3):
        decoder = chiptrace.Decoder()
        assert [e for at in range(0, len(stream), piece) for e in decoder.feed(stream[at:at + piece])] == want


@pytest.fixture
def record():
    if not ELF.is_file():
        pytest.skip("build it: make -C examples/mechatronics/firmware/rc-servo-l476")
    code = codeheat.code_map([str(ELF)], "arm-m")
    vectors = [0, 0] + [0] * 42 + [next(f["address"] for f in code.functions if f["name"] == "TIM2_IRQHandler") | 1]
    made = chiptrace.Record(code, "cortex-m4", 80e6, vectors, [str(ELF)])
    made.way = "SWO"
    return made


def test_events_read_like_an_emulation(record):
    main = next(f["address"] for f in record.code.functions if f["name"] == "main")
    for n in range(5):
        t = n * 20e6
        for at, what, value in ((0, "pc", main), (1e6, "enter", 44), (1.004e6, "exit", 44), (1.005e6, "return", 0), (2e6, "sleep", None)):
            record.event(t + at, what, value)
    core, times = record.counts()["cores"][0], record.times()["cores"][0]
    rows = coderuntime.timing(core, record.code)
    assert [(r["name"], r["count"], r["mean"], r["longest"]) for r in rows] == [("TIM2_IRQHandler", 5, 20e6, 4000)]
    heat = codeheat.picture(core, record.code)
    assert (heat["unit"], heat["way"], heat["instructions"]) == ("samples", "SWO", 5)
    assert coderuntime.cycles(core, record.code) is None
    told = coderuntime.timeline(core, times, record.code)
    assert [n if n < 0 else told["nodes"][n][3] for _, n in told["changes"][:4]] == ["main program", "TIM2_IRQHandler", "main program", -1]


def test_a_switch_of_tasks_begins_another_row(record):
    record.tasks = {0x20000010: "00" * 256, 0x20000090: "00" * 256}
    main = next(f["address"] for f in record.code.functions if f["name"] == "main")
    for t, task in ((0, 0x20000010), (10, 0x20000090), (20, 0x20000010)):
        record.event(t, "data", (0, task))
        record.event(t + 1, "pc", main)
    core = record.counts()["cores"][0]
    assert {row[3]: row[5] for row in coderuntime.call_tree(core, record.code)["nodes"] if row[1] == coderuntime.TASK} == {"main program": 0, "task 0x20000010": 2, "task 0x20000090": 1}


def test_no_openocd_is_told():
    from embeddyn.local.watch import LinkError
    with pytest.raises(LinkError):
        chiptrace.ChipTrace(9, "", "none")
