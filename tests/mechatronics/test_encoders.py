"""Motor encoders (encoders.py): the kinds, the speed estimates, the schematic part and the Control workspace's loop."""
from __future__ import annotations

import math
import os
from pathlib import Path

import pytest

from embeddyn.mechatronics import controlkit as ck
from embeddyn.mechatronics import encoders as E
from embeddyn.mechatronics.plants import MotorEncoder


def run(spec, speed=10.0, Ts=1e-3, sub=10, samples=300):
    enc = E.Encoder(spec)
    est, reading, errors = 0.0, None, []
    for k in range(1, samples + 1):
        for j in range(1, sub + 1):
            t = (k - 1) * Ts + j * Ts / sub
            reading = enc.read(speed * t, t)
        est = enc.speed(reading, t, Ts)
        errors.append(reading.position - speed * t)
    return enc, reading, est, errors


@pytest.mark.parametrize("preset", list(E.PRESETS))
def test_every_preset_reads_within_its_resolution(preset):
    spec = E.normal({"preset": preset})
    linear = spec["kind"] == "incremental" and spec["linear"]
    speed = 0.01 if linear else 10.0
    enc, reading, _, errors = run({"preset": preset}, speed=speed)
    allowed = E.resolution(spec) * 1.01 + speed * spec.get("latency", 0.0) * 1.01
    if spec["kind"] in ("sincos", "resolver"):
        allowed = max(allowed, 1e-3)
    assert max(abs(e) for e in errors) <= allowed


def test_quadrature_counts_and_levels():
    enc = E.Encoder({"kind": "incremental", "ppr": 100, "decoding": 4, "index": 1})
    line = 2 * math.pi / 100
    seen = []
    for i in range(9):                                    # two lines in eighth steps
        r = enc.read(i * line / 8 + 1e-9, i * 1e-3)
        seen.append((r.count, r.signals["a"], r.signals["b"]))
    assert [c for c, _, _ in seen] == [0, 0, 1, 1, 2, 2, 3, 3, 4]
    assert [(a, b) for _, a, b in seen[::2]] == [(1, 0), (1, 1), (0, 1), (0, 0), (1, 0)]   # A leads B going forward
    back = E.Encoder({"kind": "incremental", "ppr": 100, "decoding": 1})
    assert back.read(-line * 2.5, 0.0).count == -3


def test_hall_states_follow_the_electrical_angle():
    enc = E.Encoder({"kind": "hall", "pole_pairs": 2})
    states = set()
    for i in range(24):
        r = enc.read(i * 2 * math.pi / 24 + 1e-6, i * 1e-3)
        states.add((r.signals["u"], r.signals["v"], r.signals["w"]))
    assert len(states) == 6 and (0, 0, 0) not in states and (1, 1, 1) not in states
    assert E.counts_per_unit(enc.spec) == 12


def test_absolute_word_turns_and_latency():
    enc = E.Encoder({"kind": "absolute", "bits": 12, "multiturn_bits": 8, "latency": 1e-3})
    for k in range(0, 101):
        r = enc.read(2.5 * math.pi * k / 100, k * 1e-4)    # 1.25 turns in 10 ms
    assert r.signals["turns"] == 1
    lagging = 2.5 * math.pi * (1 - 1e-3 / 1e-2)            # the angle 1 ms earlier
    assert r.position == pytest.approx(lagging, abs=2 * math.pi / 4096 * 1.5)


def test_speed_methods():
    _, _, period, _ = run({"preset": "incremental_500", "speed": "period"})
    _, _, diff, _ = run({"preset": "incremental_500", "speed": "difference"})
    _, _, pll, _ = run({"preset": "incremental_500", "speed": "pll"})
    assert period == pytest.approx(10.0, rel=1e-6)          # exact edge times
    assert abs(diff - 10.0) <= E.resolution(E.normal({"preset": "incremental_500"})) / 1e-3 + 1e-9
    assert pll == pytest.approx(10.0, rel=0.05)
    enc = E.Encoder({"preset": "incremental_500", "speed": "period", "timeout": 0.01})
    r = enc.read(0.0, 0.0)
    for k in range(1, 50):
        r = enc.read(0.0, k * 1e-3)
    assert enc.speed(r, 0.05, 1e-3) == 0.0                   # standing still


def test_checks_warn_about_coarse_speed_and_aliasing():
    found = E.check({"preset": "gearmotor_hall_11", "speed": "difference"}, Ts=1e-3, max_speed=5.0, step=1e-3)
    assert any("coarse" in f["message"] for f in found)
    found = E.check({"preset": "incremental_2048"}, Ts=1e-3, max_speed=300.0, step=1e-3)
    assert any("alias" in f["message"] for f in found)
    with pytest.raises(E.EncoderError):
        E.normal({"kind": "incremental", "decoding": 3})


def test_motor_encoder_part_integrates_speed_and_samples():
    part = MotorEncoder(preset="incremental_500", speed_method="period", period=1e-3, integrate=1)
    x = part.initial_state()
    for k in range(1, 1001):
        x = [x[0] + 20.0 * 1e-4]
        out = part.output(k * 1e-4, x, {"speed": 20.0})
    assert out["speed_estimate"] == pytest.approx(20.0, rel=1e-3)
    assert abs(out["position"] - 2.0) <= 2 * math.pi / 2000 + 1e-9
    assert out["a"] in (0.0, 1.0) and out["z"] in (0.0, 1.0)
    ins, outs = MotorEncoder.port_names({"preset": "hall_bldc_4pp"})
    assert "u" in outs and "a" not in outs


def test_parts_and_reload(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path))
    from embeddyn.mechatronics.gui.document import instance_ports
    from embeddyn.mechatronics.gui.parts import instantiate_part, part_library
    ids = {p["id"] for p in part_library()}
    assert {"encoder", *(f"encoder_{k}" for k in E.PRESETS)} <= ids
    made = instantiate_part("encoder_absolute_multiturn_23bit", "enc", Path("."), {})
    ports = [p["name"] for p in instance_ports(made["node"]["spec"], Path("."), made["signals"], [])]
    assert "turns" in ports and "a" not in ports
    MotorEncoder(**made["node"]["spec"]["options"]["parameters"])


def test_control_loop_with_an_encoder():
    base = {"plant": {"template": "dc_motor_speed"}, "sample_time": 1e-3, "controller": {"kind": "pid", "kp": 20, "ki": 40},
            "test": {"duration": 1.5, "reference": 1, "limits": [-24, 24]}}
    ideal = ck.analyse(base)["step"]["metrics"]
    good = ck.analyse({**base, "sensor": {"preset": "incremental_500", "speed": "period"}})
    coarse = ck.analyse({**base, "sensor": {"preset": "hall_bldc_4pp", "speed": "period"}})
    assert good["step"]["sensor"]["measures"] == "speed"
    assert good["step"]["metrics"]["iae"] == pytest.approx(ideal["iae"], rel=0.1)
    assert coarse["step"]["sensor"]["error_rms"] > 5 * good["step"]["sensor"]["error_rms"]
    assert any(f["level"] == "warning" and f["message"].startswith("encoder:") for f in coarse["findings"])
    position = ck.analyse({"plant": {"template": "dc_motor_position"}, "sample_time": 1e-3, "controller": {"kind": "pid", "kp": 10, "ki": 0.5, "kd": 0.5},
                           "test": {"duration": 1}, "sensor": {"preset": "incremental_500"}})
    assert position["step"]["sensor"]["measures"] == "position" and position["closed"]["stable"]


class _Recorder:
    """A Renode client stub: records the virtual time of every pin change."""

    def __init__(self) -> None:
        self.time = 0
        self.changes: list[tuple[int, str, int, bool]] = []
        self.runs: list[int] = []

    def run_for(self, us: int) -> None:
        assert us > 0
        self.runs.append(us)
        self.time += us

    def gpio_set(self, machine, peripheral, pin, level) -> None:
        self.changes.append((self.time, peripheral, pin, level))

    def __getattr__(self, name):                     # reads of outputs: none bound here
        raise AttributeError(name)


def _adapter(binding):
    from embeddyn.mechatronics.adapters.renode import RenodeAdapter
    adapter = RenodeAdapter(machine="mcu", inline_bindings=[binding])
    adapter.prepare({})
    adapter.client = _Recorder()
    return adapter


def _decode(changes, pins):
    """A firmware's quadrature decoder (an interrupt on every edge of A and B)."""
    from embeddyn.mechatronics.adapters.renode import QUADRATURE
    level = {}
    count, state = 0, None
    table = {levels: i for i, levels in enumerate(QUADRATURE)}
    for t, obj, pin, value in changes:
        level[(obj, pin)] = value
        if len(level) < 2:
            continue
        now = table[(level[tuple(pins[0])], level[tuple(pins[1])])]
        if state is not None:
            diff = (now - state) % 4
            assert diff in (0, 1, 3), "a skipped state: the decoder would lose the direction"
            count += {0: 0, 1: 1, 3: -1}[diff]
        state = now
    return count


def test_renode_quadrature_input_delivers_every_edge():
    pins = [["sysbus.gpioPortA", 0], ["sysbus.gpioPortA", 1]]
    adapter = _adapter({"signal": "enc.count", "object": "sysbus", "property": "quadrature", "direction": "input", "pins": pins})
    rec = adapter.client
    counts = [0, 37, 120, 119, 60, 2000, 2000]                 # forward, back, a burst past the edge budget
    for k, c in enumerate(counts):
        adapter._apply_inputs({"enc.count": c})
        backlog = adapter._run_with_edges(1000)
        adapter._now_us += 1000
    while backlog:                                             # the burst finishes in later steps
        adapter._apply_inputs({"enc.count": counts[-1]})
        backlog = adapter._run_with_edges(1000)
    assert _decode(rec.changes, pins) == counts[-1]
    times = [t for t, *_ in rec.changes]
    assert times == sorted(times) and sum(rec.runs) == rec.time
    per_step = {}
    for t, *_ in rec.changes:
        per_step[t // 1000] = per_step.get(t // 1000, 0) + 1
    assert max(per_step.values()) <= 256                        # the budget a step


def test_renode_hall_input_and_binding_checks():
    from embeddyn.mechatronics.adapters.renode import HALL
    pins = [["sysbus.gpioPortB", 6], ["sysbus.gpioPortB", 7], ["sysbus.gpioPortB", 8]]
    adapter = _adapter({"signal": "hall.count", "object": "sysbus", "property": "quadrature", "direction": "input", "pins": pins, "mode": "hall"})
    for c in (0, 7):
        adapter._apply_inputs({"hall.count": c})
        adapter._run_with_edges(1000)
    level = {}
    seen = []
    for _, obj, pin, value in adapter.client.changes:
        level[pin] = value
        if len(level) == 3:
            seen.append((level[6], level[7], level[8]))
    assert seen[-1] == HALL[7 % 6] and len(set(seen)) == 6
    from embeddyn.mechatronics.adapters.renode import RenodeAdapter
    with pytest.raises(ValueError):
        RenodeAdapter(machine="mcu", inline_bindings=[{"signal": "x", "property": "quadrature", "direction": "input", "pins": [["a", 1]]}]).prepare({})
    # the encoder model and the adapter agree on the levels
    enc = E.Encoder({"kind": "incremental", "ppr": 100, "decoding": 4})
    from embeddyn.mechatronics.adapters.renode import encoder_levels
    for i in range(16):
        r = enc.read((i + 0.5) * 2 * math.pi / 400, i * 1e-3)
        assert encoder_levels("quadrature", r.count) == (bool(r.signals["a"]), bool(r.signals["b"]))


FW = Path(__file__).parent / "fixtures" / "encoder_fw"


@pytest.mark.skipif(not os.environ.get("RENODE_BIN") or not os.environ.get("ARM_GCC"),
                    reason="set RENODE_BIN and ARM_GCC (an arm-none-eabi-gcc for Cortex-M0+)")
def test_firmware_in_renode_counts_every_edge(tmp_path, monkeypatch):
    """A shaft at up to ±60 rad/s on a 500-line encoder (19 edges a 1 ms step): the firmware's interrupt decoder
    ends on the encoder's count, never seeing a skipped state."""
    import csv
    import subprocess
    import yaml
    from embeddyn.mechatronics.boardkit import emulations
    elf = tmp_path / "fw.elf"
    subprocess.run([os.environ["ARM_GCC"], "-mcpu=cortex-m0plus", "-mthumb", "-O2", "-nostdlib", "-ffreestanding",
                    "-T", str(FW / "fw.ld"), "-o", str(elf), str(FW / "fw.c")], check=True)
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("EMBEDDYN_EMULATIONS_DIR", str(tmp_path / "emus"))
    (tmp_path / "emus").mkdir()
    (tmp_path / "emus" / "enc_fw.emulation.yaml").write_text(yaml.safe_dump({
        "name": "Encoder counter", "platform": str(FW / "enc.repl"), "machine": "mcu", "firmware": str(elf), "quantum": 1e-6,
        "monitor": ["cpu VectorTableOffset 0x08000000"],
        "signals": [{"name": "encoder", "what": "encoder_in", "pin": "gpioPortA 0, gpioPortA 1"},
                    {"name": "count", "what": "variable_out", "symbol": "enc_count", "format": "int32"},
                    {"name": "errors", "what": "variable_out", "symbol": "enc_errors", "format": "uint32"}]}))
    doc = emulations.read(emulations.path_of("enc_fw"))
    signal = lambda d, u="": {"domain": d, "unit": u, "initial": 0.0}          # noqa: E731
    project = {"name": "encoder into firmware", "step_seconds": 0.001, "duration_seconds": 0.5,
               "signals": {"gen.value": signal("environment", "rad/s"), "mcu.encoder": signal("firmware"),
                           "mcu.count": signal("firmware"), "mcu.errors": signal("firmware")},
               "instances": {
                   "gen": {"domain": "environment", "model": "embeddyn.mechatronics.gui.sources:FunctionGenerator",
                           "options": {"backend": "python", "max_step": 1e-4, "inputs": {}, "outputs": {"value": "gen.value"},
                                       "parameters": {"waveform": "sine", "amplitude": 60.0, "frequency": 2.0}}},
                   "enc": {"domain": "mechanical", "model": "embeddyn.mechatronics.plants:MotorEncoder",
                           "options": {"backend": "python", "max_step": 1e-5, "inputs": {"speed": "gen.value"},
                                       "outputs": {"count": "mcu.encoder"},
                                       "parameters": {"preset": "incremental_500", "integrate": 1, "period": 0.001}}},
                   "mcu": {"domain": "firmware", "model": "renode", "options": emulations.options(doc, "mcu")}}}
    (tmp_path / "proj.yaml").write_text(yaml.safe_dump(project, sort_keys=False))
    import sys
    subprocess.run([sys.executable, "-m", "embeddyn", "mechatronics", "run", str(tmp_path / "proj.yaml"), "-o", str(tmp_path / "run.csv"),
                    "--output-root", str(tmp_path / "runs")], check=True, capture_output=True, timeout=600)
    rows = list(csv.DictReader(open(tmp_path / "run.csv")))
    last = rows[-1]
    assert float(last["mcu.errors"]) == 0
    assert float(last["mcu.count"]) == float(last["mcu.encoder"])       # standing still at the end: all counted
    assert max(float(r["mcu.encoder"]) for r in rows) > 3000


def _events(sensor, Ts=0.001, n=400):
    """What the hardware hands the firmware along a speed-up, reversal and stop, and the model's position and speed."""
    enc = E.Encoder(sensor)
    spec = enc.spec
    out, want = [], []
    angle, t, sub = 0.0, 0.0, 20
    last_edge = -1.0
    for k in range(n):
        for _ in range(sub):
            t += Ts / sub
            w = 40 * math.sin(2 * math.pi * t / (n * Ts) * 1.5)
            angle += w * Ts / sub
            r = enc.read(angle, t)
            for edge in [x for x in enc.edges if x > last_edge]:       # a capture unit's edge times
                out.append(f"e {edge!r} {enc.edge_sign}")
                last_edge = edge
        kind = spec["kind"]
        if kind == "incremental":
            out.append(f"t {int(r.count) & 0xffff}")
        elif kind == "hall":
            out.append(f"h {int(r.signals['u'])} {int(r.signals['v'])} {int(r.signals['w'])}")
        elif kind == "absolute":
            out.append(f"w {int(r.signals['word'])} {int(r.signals.get('turns', 0))}")
        elif kind == "sincos":                                       # with the squared signals' counter
            quarters = math.floor(enc._shaft(angle) * spec["periods"] / (math.pi / 2))
            out.append(f"q {r.signals['sin']!r} {r.signals['cos']!r} {quarters}")
        else:
            out.append(f"s {r.signals['sin']!r} {r.signals['cos']!r}")
        want.append((r.position, enc.speed(r, t, Ts)))
        out.append(f"S {t!r}")
    return out, want


def _run_encoder_code(lang, sensor, events, tmp_path):
    import subprocess
    from embeddyn.mechatronics import encodercode
    code = encodercode.CODE[lang]("test enc", sensor, 0.001)
    feed = "\n".join(events) + "\n"
    if lang == "c":
        main = code.replace("#include <math.h>", "#include <math.h>\n#include <stdint.h>\n#include <stdio.h>") + r'''
int main(void)
{
	struct test_enc e;
	test_enc_reset(&e);
	char op;
	while (scanf(" %c", &op) == 1) {
		if (op == 't') { unsigned v; scanf("%u", &v); test_enc_from_timer16(&e, (uint16_t)v); }
		else if (op == 'h') { int u, v, w; scanf("%d %d %d", &u, &v, &w); test_enc_from_hall(&e, u, v, w); }
		else if (op == 'w') { unsigned v; int turns; scanf("%u %d", &v, &turns); test_enc_from_word(&e, v, turns); }
		else if (op == 's') { double s, c; scanf("%lf %lf", &s, &c); test_enc_from_sincos(&e, (float)s, (float)c); }
		else if (op == 'e') { double t; int d; scanf("%lf %d", &t, &d); test_enc_edge(&e, (float)t, d); }
		else if (op == 'q') { double s, c; int q; scanf("%lf %lf %d", &s, &c, &q); test_enc_from_sincos_counted(&e, (float)s, (float)c, q); }
		else if (op == 'S') { double now; scanf("%lf", &now); float v = test_enc_sample(&e, (float)now); printf("%.9g %.9g\n", e.position, v); }
	}
	return 0;
}
'''
        (tmp_path / "m.c").write_text(main, encoding="utf-8")
        subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-result", "-O1", "-o", str(tmp_path / "m"), str(tmp_path / "m.c"), "-lm"], check=True)
        cmd = [str(tmp_path / "m")]
    elif lang == "rust":
        main = "#![deny(warnings)]\n" + code + r'''
fn main() {
    use std::io::Read;
    let mut text = String::new();
    std::io::stdin().read_to_string(&mut text).unwrap();
    let mut e = TestEnc::new();
    for line in text.lines() {
        let f: Vec<&str> = line.split_whitespace().collect();
        match f[0] {
            "t" => e.from_timer16(f[1].parse().unwrap()),
            "h" => e.from_hall(f[1] == "1", f[2] == "1", f[3] == "1"),
            "w" => e.from_word(f[1].parse().unwrap(), f[2].parse().unwrap()),
            "q" => e.from_sincos_counted(f[1].parse::<f64>().unwrap() as f32, f[2].parse::<f64>().unwrap() as f32, f[3].parse().unwrap()),
            "e" => e.edge(f[1].parse::<f64>().unwrap() as f32, f[2].parse().unwrap()),
            "s" => e.from_sincos(f[1].parse::<f64>().unwrap() as f32, f[2].parse::<f64>().unwrap() as f32),
            _ => { let v = e.sample(f[1].parse::<f64>().unwrap() as f32); println!("{} {}", e.position, v); }
        }
    }
}
'''
        (tmp_path / "m.rs").write_text(main, encoding="utf-8")
        subprocess.run(["rustc", "-O", "--edition", "2021", "-o", str(tmp_path / "m"), str(tmp_path / "m.rs")], check=True)
        cmd = [str(tmp_path / "m")]
    else:
        main = code + r'''
const lines = require("fs").readFileSync(0, "utf8").split("\n").filter(Boolean);
const e = new TestEnc();
const out: string[] = [];
for (const line of lines) {
  const f = line.split(" ");
  if (f[0] === "t") e.fromTimer16(Number(f[1]));
  else if (f[0] === "h") e.fromHall(f[1] === "1", f[2] === "1", f[3] === "1");
  else if (f[0] === "w") e.fromWord(Number(f[1]), Number(f[2]));
  else if (f[0] === "q") e.fromSincosCounted(Number(f[1]), Number(f[2]), Number(f[3]));
  else if (f[0] === "e") e.edge(Number(f[1]), Number(f[2]));
  else if (f[0] === "s") e.fromSincos(Number(f[1]), Number(f[2]));
  else { const v = e.sample(Number(f[1])); out.push(`${e.position} ${v}`); }
}
console.log(out.join("\n"));
'''
        main = main.replace("export class", "class")
        (tmp_path / "m.ts").write_text("declare const require: any;\n" + main)
        cmd = ["node", "--experimental-strip-types", "--no-warnings", str(tmp_path / "m.ts")]
    got = subprocess.run(cmd, input=feed, capture_output=True, text=True, check=True).stdout.split("\n")
    return [tuple(float(x) for x in line.split()) for line in got if line.strip()]


ENCODER_CODE_CASES = [
    {"preset": "incremental_500", "speed": "difference"},
    {"preset": "incremental_500", "speed": "period"},
    {"preset": "gearmotor_hall_11", "speed": "period"},
    {"preset": "incremental_2048", "speed": "pll", "bandwidth": 80},
    {"preset": "gearmotor_hall_11", "speed": "filtered", "tau": 0.01},
    {"preset": "absolute_12bit", "speed": "pll", "bandwidth": 150},
    {"preset": "absolute_multiturn_23bit", "speed": "difference"},
    {"preset": "sincos_512", "speed": "filtered", "tau": 0.004},
    {"preset": "resolver_1x", "speed": "pll", "bandwidth": 100},
]


@pytest.mark.parametrize("lang", ["c", "rust", "typescript"])
def test_encoder_code_matches_the_model(lang, tmp_path):
    import shutil
    if not shutil.which({"c": "gcc", "rust": "rustc", "typescript": "node"}[lang]):
        pytest.skip(f"no compiler for {lang}")
    for i, sensor in enumerate(ENCODER_CODE_CASES):
        events, want = _events(sensor)
        d = tmp_path / str(i)
        d.mkdir()
        got = _run_encoder_code(lang, sensor, events, d)
        assert len(got) == len(want)
        res = E.resolution(E.normal(sensor))
        for (p, v), (wp, wv) in zip(got, want):
            assert abs(p - wp) <= res * 1.01 + 1e-4 * abs(wp), (sensor, p, wp)
            assert abs(v - wv) <= 0.02 * max(1.0, abs(wv)) + res / 0.001 * 0.01, (sensor, v, wv)


def test_code_dialog_has_the_encoder_and_compiles(tmp_path, monkeypatch):
    import shutil
    import subprocess
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    from embeddyn.mechatronics.gui import control
    doc = {"id": "m", "plant": {"template": "dc_motor_speed"}, "sample_time": 0.001,
           "controller": {"kind": "pid", "kp": 20, "ki": 40}, "sensor": {"preset": "gearmotor_hall_11", "speed": "period"}}
    code = control.compute({"doc": doc})["code"]
    assert all("encoder" in text.split("made by embeddyn")[-1] for text in code.values())
    if shutil.which("gcc"):
        (tmp_path / "m.h").write_text(code["c"], encoding="utf-8")
        (tmp_path / "m.c").write_text('#include "m.h"\n')              # as firmware does: clang calls what a main file does not use a mistake
        subprocess.run(["gcc", "-std=c99", "-Wall", "-Wextra", "-Werror", "-fsyntax-only", str(tmp_path / "m.c")], check=True)
    if shutil.which("rustc"):
        (tmp_path / "m.rs").write_text("#![deny(warnings)]\n" + code["rust"], encoding="utf-8")
        subprocess.run(["rustc", "--crate-type", "lib", "--edition", "2021", "-o", str(tmp_path / "m.rlib"), str(tmp_path / "m.rs")], check=True)
    assert "encoder" not in control.compute({"doc": {**doc, "sensor": None}})["code"]["c"].lower()
