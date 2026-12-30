"""What the counts say about calls, time, tasks, cycles and memory (embeddyn/local/coderuntime.py)."""
import csv
import io
import json
import os
import subprocess
from pathlib import Path

import pytest

from embeddyn.local import codeheat, coderuntime

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples/mechatronics"
SERVO, RTOS = EXAMPLES / "firmware/rc-servo-l476.elf", EXAMPLES / "firmware/freertos-tasks-l476.elf"
renode = pytest.mark.skipif(not os.environ.get("RENODE_BIN"), reason="RENODE_BIN needed")


@pytest.fixture(scope="module")
def code():
    if not SERVO.is_file():
        pytest.skip("build it: make -C examples/mechatronics/firmware/rc-servo-l476")
    return codeheat.code_map([str(SERVO)], "arm-m")


def index(code, name):
    return next(i for i, f in enumerate(code.functions) if f["name"] == name)


@pytest.fixture
def core(code):
    """main calls adc_read; TIM2 comes three times and calls uart_put_int."""
    main, adc, tim, put = (code.functions[index(code, n)]["address"] for n in ("main", "adc_read", "TIM2_IRQHandler", "uart_put_int"))
    return {"machine": "m", "name": "cpu", "model": "cortex-m4f", "architecture": "arm-m", "mips": 80, "start_us": 0, "now_us": 60_000, "files": [str(SERVO)],
            "nodes": [[-1, 1, 0, 0, 0, 0, 0, 0, 0, 0], [0, 0, main, 50, 1, 0, 0, 0, 10, 10], [1, 0, adc, 20, 2, 300, 1000, 1000, 100, 1100],
                      [-1, 2, 0, 0, 0, 0, 0, 0, 0, 0], [3, 0, tim, 30, 3, 9000, 19_000_000, 21_000_000, 0, 40_000_000], [4, 0, put, 6, 1, 90, 0, 0, 500, 500]],
            "loops": [[1, main + 100, main + 180, 3, 19_000_000, 21_000_000, 1_000_000, 41_000_000], [1, main + 40, main + 44, 9, 10, 10, 100, 190]],
            "task_variable": "", "tasks": [], "memory_state": "on", "devices": [], "memory": [],
            "blocks": [[main, 2, 25], [adc, 4, 5], [tim, 3, 10], [put, 6, 1]], "edges": [[main, adc, 2]], "interrupts": [[tim, 3]], "history": [], "instructions": 106}


def test_totals_go_up_the_tree(core, code):
    tree = coderuntime.call_tree(core, code)
    by = {row[3]: row for row in tree["nodes"]}
    assert by["main program"][5] == by["main"][5] == 70 and by["interrupts"][5] == by["TIM2_IRQHandler"][5] == 36
    assert {d["name"]: d["chain"] for d in tree["deepest"]} == {"main program": ["main", "adc_read"], "TIM2_IRQHandler": ["TIM2_IRQHandler", "uart_put_int"]}


def test_the_main_loop_is_the_one_that_still_goes_round(core, code):
    rows = coderuntime.timing(core, code)
    assert [r["kind"] for r in rows] == ["loop", "interrupt", "function"]
    assert (rows[0]["function"], rows[0]["mean"], rows[0]["in"]) == (index(code, "main"), 20_000_000, "main program") and rows[0]["line"] > 0
    assert (rows[1]["name"], rows[1]["least"], rows[1]["mean"], rows[1]["most"], rows[1]["longest"]) == ("TIM2_IRQHandler", 19_000_000, 20_000_000, 21_000_000, 9000)


def test_cycles_of_instructions():
    def of(kind, text):
        return coderuntime.instruction_cycles(kind, bytes.fromhex(text))
    assert of("m4", "0878") == (1, 2, False)                       # ldrb r0, [r1]
    assert of("m0", "0878") == (2, 2, False)
    assert of("m4", "10b5") == (3, 3, False)                       # push {r4, lr}
    assert of("m4", "10bd") == (4, 6, False)                       # pop {r4, pc}
    assert of("m4", "7047") == (2, 4, False)                       # bx lr
    assert of("m4", "fed1") == (1, 1, True)                        # bne: the refill only when it is taken
    assert of("m4", "91fbf0f0") == (2, 12, False)                  # sdiv
    assert of("m4", "00f000f8") == (2, 4, False)                   # bl
    assert of("m4", "80ee200a") == (14, 14, False)                 # vdiv.f32


def test_cycles_are_a_range_or_what_the_core_counted(core, code):
    made = coderuntime.cycles(core, code)
    least, most = (sum(f[k] for f in made["functions"]) for k in (1, 2))
    assert not made["exact"] and core["instructions"] <= least <= most and made["interrupts"] == [3 * 22, 3 * 24]
    assert coderuntime.cycles({**core, "model": "cortex-a9"}, code) is None
    counted = coderuntime.cycles({**core, "cycles": 9, "blocks": [[core["blocks"][0][0], 2, 25, 9]]}, code)
    assert counted["exact"] and counted["functions"] == [[index(code, "main"), 9, 9]]


def test_memory_is_told_by_variable_and_register(core, code):
    main = core["blocks"][0][0]
    at, size, name, _ = next(row for row in coderuntime.code_objects(code) if row[3] and row[1] >= 4)
    made = coderuntime.memory({**core, "devices": [[0x40000000, "sysbus.timer2"]], "memory": [[at, main, 5, 1], [0x40000000, main, 0, 2], [0x20017FF0, main, 3, 3]]}, code)
    by = {row["kind"]: row for row in made["rows"]}
    assert (by["variable"]["name"], by["variable"]["size"], by["variable"]["reads"], by["variable"]["by"]) == (name, size, 5, [[index(code, "main"), 5, 1]])
    assert by["register"]["name"] == "timer2 0x40000000" and by["register"]["writes"] == 2 and by["other"]["reads"] == 3


def test_files_for_other_tools(core, code):
    folded = coderuntime.export("folded", core, None, code)
    assert "main program;main;adc_read 20\n" in folded and sum(int(line.rsplit(" ", 1)[1]) for line in folded.splitlines()) == 106
    grind = coderuntime.export("callgrind", core, None, code)
    assert "events: Instructions" in grind and "calls=2 " in grind
    cover = coderuntime.export("lcov", core, None, code)
    assert "FNDA:10,TIM2_IRQHandler" in cover and cover.count("SF:") == cover.count("end_of_record") > 0
    table = list(csv.DictReader(io.StringIO(coderuntime.export("csv", core, None, code))))
    assert next(r for r in table if r["function"] == "main")["instructions"] == "50"
    times = {"now_ns": 5000, "moments_lost": False, "changes_lost": False, "moments": [[0, 1], [100, 2], [400, 1], [500, 4], [900, 1], [1000, -1]], "changes": [[0, 0], [500, 4], [900, 0], [1000, -1]]}
    events = json.loads(coderuntime.export("trace", core, times, code))["traceEvents"]
    for tid in {e["tid"] for e in events}:                         # every begin has its end, in order
        opened = []
        for e in (e for e in events if e["tid"] == tid):
            if e["ph"] == "B":
                opened.append(e["name"])
            elif e["ph"] == "E":
                assert opened.pop() == e["name"]
    with pytest.raises(LookupError):
        coderuntime.export("trace", core, None, code)
    with pytest.raises(LookupError):
        coderuntime.export("exe", core, None, code)


def run(elf, script, seconds, memory=False):
    meter = codeheat.Meter(memory)
    said = subprocess.run([os.environ["RENODE_BIN"], "--disable-gui", "--console", "--plain", "-e",
                           f'$bin=@{elf}; include @{EXAMPLES}/renode/{script}; emulation SetGlobalAdvanceImmediately true; {meter.commands()}; '
                           f'emulation RunFor "{seconds}"; emulation CodeHeatStop; quit'], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120).stdout
    data = meter.read()
    assert data, said[-2000:]
    core = data["cores"][0]
    return core, meter.read(".time")["cores"][0], codeheat.code_map(core["files"], core["architecture"])


@renode
def test_bare_metal_in_renode():
    core, times, code = run(SERVO, "stm32l476-servo.resc", 0.21, memory=True)
    tree = coderuntime.call_tree(core, code)["nodes"]
    assert sum(row[4] for row in tree) == core["instructions"]
    rows = {(r["kind"], r["name"].split()[0]): r for r in coderuntime.timing(core, code)}
    assert rows["interrupt", "TIM2_IRQHandler"]["mean"] == pytest.approx(20e6, rel=0.001) and rows["loop", "loop"]["mean"] == pytest.approx(20e6, rel=0.001)
    assert times["changes"][-1][1] == -1 and times["now_ns"] == 210_000_000     # it sleeps to the end
    assert all(a[0] <= b[0] for a, b in zip(times["moments"], times["moments"][1:]))
    assert core["memory_state"] == "on" and any(r["kind"] == "register" and r["name"].startswith("timer2") for r in coderuntime.memory(core, code)["rows"])


@renode
@pytest.mark.skipif(not RTOS.exists(), reason="build it: examples/mechatronics/firmware/freertos-tasks-l476")
def test_tasks_of_freertos_have_their_names():
    core, times, code = run(RTOS, "stm32l476-servo.resc", 0.1)
    told = coderuntime.timeline(core, times, code)
    names = {told["nodes"][at][3] for _, at in times["changes"] if at >= 0}
    assert {"sample", "filter", "IDLE", "SysTick_Handler", "TIM2_IRQHandler", "PendSV_Handler"} <= names
    assert sum(row[4] for row in told["nodes"]) == core["instructions"]
    tick = next(r for r in coderuntime.timing(core, code) if r["name"] == "SysTick_Handler")
    assert tick["mean"] == pytest.approx(1e6, rel=0.01)


@renode
def test_an_arduino_sketch_without_names():
    core, times, code = run(EXAMPLES / "firmware/neopixel-ring-uno.hex", "neopixel-ring-uno.resc", 0.1)
    tree = coderuntime.call_tree(core, code)["nodes"]
    assert sum(row[4] for row in tree) == core["instructions"] and core["cycles"] == pytest.approx(1.6e6, rel=0.001)
    made = codeheat.picture(core, code)
    assert sum(row[1] for row in coderuntime.cycles(core, code, made["extra"])["functions"]) == core["cycles"]
    interrupts, main = (next(row[5] for row in tree if row[3] == name) for name in ("interrupts", "main program"))
    assert 0 < interrupts < main / 20                              # the timer's handler returns: the sketch is not filed under it
    assert next(r for r in coderuntime.timing(core, code) if r["kind"] == "interrupt")["mean"] == pytest.approx(1.024e6, rel=0.01)     # millis()
