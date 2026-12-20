"""The firmware side of an encoder (encoders.py) as Rust, TypeScript or C: the position from what the hardware gives
(a counter, the hall levels, an absolute word, sin and cos) and the speed estimate the Control workspace used
(difference, filter, PLL or the edge period), once a sample. It computes what ``encoders.Encoder`` does.

The API, in every language (``Enc`` is the type's name):

- ``from_count(count)``: incremental and hall: the counter (from a timer in encoder mode or your own decoder);
  ``from_timer16(raw)``: a 16-bit timer counter, its wrap undone;
- ``from_hall(u, v, w)``: hall: the three levels, counted;
- ``from_word(word, turns)``: absolute: the word and the turn counter (0 for a single-turn encoder);
- ``from_sincos(sin, cos)``: sin/cos and resolver: the two signals, the periods counted from them (below half a
  period a sample);
- ``from_sincos_counted(sin, cos, quarters)``: the same with a counter of the squared signals' edges (a timer in
  encoder mode on the comparator outputs), at any speed;
- ``edge(time, direction)``: the edge period method: a capture of an edge, its time in seconds, +1 or −1;
- ``sample(now)``: once every sample time: the speed; ``position`` is the position.
"""
from __future__ import annotations

import math
from typing import Any

from . import encoders


def _ident(name: str) -> tuple[str, str]:
    ident = "".join(c if c.isalnum() else "_" for c in name.lower()).strip("_") or "encoder"
    if ident[0].isdigit():
        ident = "e_" + ident
    return ident, "".join(part.capitalize() for part in ident.split("_") if part)


def constants(sensor: dict[str, Any], Ts: float) -> dict[str, Any]:
    s = encoders.normal(sensor)
    kind = s["kind"]
    return {
        "kind": kind, "method": s["speed"], "Ts": float(Ts),
        "per_count": encoders.unit_angle(s) / encoders.counts_per_unit(s) if kind in ("incremental", "hall") else 0.0,
        "resolution": encoders.resolution(s),
        "filter_a": Ts / (s["tau"] + Ts), "bw": s["bandwidth"], "timeout": s["timeout"],
        "word_scale": 2 * math.pi / 2 ** int(s.get("bits", 1)), "gear": s["gear_ratio"],
        "multiturn": int(s.get("multiturn_bits", 0) or 0) > 0,
        "periods": (s.get("periods", 1) if kind == "sincos" else s.get("pole_pairs", 1)) * s["gear_ratio"],
        "title": s.get("name") or encoders.KINDS[kind]["title"],
    }


def _num(v: float, digits: int = 9) -> str:
    text = f"{float(v):.{digits}g}"
    return text if any(c in text for c in ".e") else text + ".0"


HALL_ORDER = {0b101: 0, 0b100: 1, 0b110: 2, 0b010: 3, 0b011: 4, 0b001: 5}   # (u<<2|v<<1|w) -> sector (adapters/renode.HALL)


def _hall_table(missing: str) -> list[str]:
    return [str(HALL_ORDER.get(i, missing)) for i in range(8)]


def c_code(name: str, sensor: dict[str, Any], Ts: float) -> str:
    k = constants(sensor, Ts)
    ident, _ = _ident(name)
    P = f"{ident.upper()}"
    f = lambda v: _num(v) + "f"                    # noqa: E731
    lines = [f"/* The encoder's side: {k['title']}, its position and speed every {Ts:g} s ({encoders.SPEEDS[k['method']]}). */",
             "#include <math.h>", "",
             f"#define {P}_RESOLUTION {f(k['resolution'])}",
             f"struct {ident} {{",
             "\tfloat position, speed, prev, pll_angle, t_last, t_prev;",
             "\tint32_t count, turns, periods;",
             "\tint16_t timer_last;",
             "\tuint8_t started, hall_last, edges;",
             "\tint8_t direction;",
             "\tfloat last_angle;",
             "};", "",
             f"static inline void {ident}_reset(struct {ident} *e)", "{",
             "\t*e = (struct " + ident + "){0};", "}", "",
             f"static inline void {ident}_from_count(struct {ident} *e, int32_t count)", "{",
             "\te->count = count;",
             f"\te->position = (float)count * {f(k['per_count'])};", "}", "",
             f"static inline void {ident}_from_timer16(struct {ident} *e, uint16_t raw)", "{",
             "\tif (e->started & 2)",
             "\t\te->count += (int16_t)(raw - (uint16_t)e->timer_last);",
             "\telse",
             "\t\te->count = (int16_t)raw;",
             "\te->timer_last = (int16_t)raw;",
             "\te->started |= 2;",
             f"\t{ident}_from_count(e, e->count);", "}", "",
             f"static const int8_t {ident}_hall_sector[8] = {{ {', '.join(_hall_table('-1'))} }};", "",
             f"static inline void {ident}_from_hall(struct {ident} *e, int u, int v, int w)", "{",
             f"\tint8_t now = {ident}_hall_sector[(u ? 4 : 0) | (v ? 2 : 0) | (w ? 1 : 0)];",
             "\tif (now < 0)",
             "\t\treturn;                 /* 000 or 111: a sensor fault */",
             "\tif (e->started & 4) {",
             "\t\tint step = (now - e->hall_last + 6) % 6;",
             "\t\tif (step == 1)",
             "\t\t\te->count++;",
             "\t\telse if (step == 5)",
             "\t\t\te->count--;",
             "\t} else {",
             "\t\te->count = now;",
             "\t}",
             "\te->hall_last = (uint8_t)now;",
             "\te->started |= 4;",
             f"\t{ident}_from_count(e, e->count);", "}", "",
             f"static inline void {ident}_from_word(struct {ident} *e, uint32_t word, int32_t turns)", "{",
             f"\tfloat single = (float)word * {f(k['word_scale'])};"]
    if k["multiturn"]:
        lines += [f"\te->position = ((float)turns * 6.28318531f + single) / {f(k['gear'])};"]
    else:
        lines += ["\t(void)turns;",
                  "\tif (e->started & 8) {",
                  "\t\tif (single - e->last_angle > 3.14159265f)",
                  "\t\t\te->turns--;",
                  "\t\telse if (single - e->last_angle < -3.14159265f)",
                  "\t\t\te->turns++;",
                  "\t}",
                  "\te->last_angle = single;",
                  "\te->started |= 8;",
                  f"\te->position = ((float)e->turns * 6.28318531f + single) / {f(k['gear'])};"]
    lines += ["}", "",
              f"static inline void {ident}_from_sincos(struct {ident} *e, float s, float c)", "{",
              "\tfloat a = atan2f(s, c);",
              "\tif (a < 0.0f)",
              "\t\ta += 6.28318531f;",
              "\tif (e->started & 16) {",
              "\t\tif (a - e->last_angle > 3.14159265f)",
              "\t\t\te->periods--;",
              "\t\telse if (a - e->last_angle < -3.14159265f)",
              "\t\t\te->periods++;",
              "\t} else if (a > 3.14159265f) {",
              "\t\te->periods = -1;        /* the first reading: within half a period of zero */",
              "\t}",
              "\te->last_angle = a;",
              "\te->started |= 16;",
              f"\te->position = ((float)e->periods * 6.28318531f + a) / {f(k['periods'])};", "}", "",
              "/* sin/cos with the counter of the squared signals' edges (4 a period): any speed. */",
              f"static inline void {ident}_from_sincos_counted(struct {ident} *e, float s, float c, int32_t quarters)", "{",
              "\tfloat a = atan2f(s, c);",
              "\tif (a < 0.0f)",
              "\t\ta += 6.28318531f;",
              "\tfloat coarse = (float)quarters * 1.57079633f + 0.785398163f;",
              "\te->periods = (int32_t)floorf((coarse - a) / 6.28318531f + 0.5f);",
              "\te->last_angle = a;",
              "\te->started |= 16;",
              f"\te->position = ((float)e->periods * 6.28318531f + a) / {f(k['periods'])};", "}", "",
              "/* A captured edge: its time (s) and direction (+1, -1). */",
              f"static inline void {ident}_edge(struct {ident} *e, float t, int direction)", "{",
              "\tif (direction != e->direction)",
              "\t\te->edges = 0;",
              "\te->direction = (int8_t)direction;",
              "\te->t_prev = e->t_last;",
              "\te->t_last = t;",
              "\tif (e->edges < 2)",
              "\t\te->edges++;", "}", "",
              f"/* Once every {Ts:g} s, after the position was updated: the speed. */",
              f"static inline float {ident}_sample(struct {ident} *e, float now)", "{"]
    m = k["method"]
    if m == "period":
        lines += ["\t(void)now;",
                  f"\tif (e->edges >= 2 && now - e->t_last < {f(k['timeout'])}) {{",
                  "\t\tfloat dt = e->t_last - e->t_prev;",
                  f"\t\tfloat v = dt > 0.0f ? (float)e->direction * {P}_RESOLUTION / dt : 0.0f;",
                  "\t\tfloat since = now - e->t_last;",
                  "\t\tif (since > dt)",
                  f"\t\t\tv = (float)e->direction * {P}_RESOLUTION / since;",
                  "\t\te->speed = v;",
                  "\t} else {",
                  "\t\te->speed = 0.0f;",
                  "\t}"]
    elif m == "pll":
        bw = k["bw"]
        lines += ["\t(void)now;",
                  "\tif (!(e->started & 1))",
                  "\t\te->pll_angle = e->position;",
                  "\tfloat err = e->position - e->pll_angle;",
                  f"\te->speed += {f(bw * bw * Ts)} * err;",
                  f"\te->pll_angle += (e->speed + {f(2 * bw)} * err) * {f(Ts)};"]
    elif m == "filtered":
        lines += ["\t(void)now;",
                  f"\tfloat raw = (e->started & 1) ? (e->position - e->prev) / {f(Ts)} : 0.0f;",
                  f"\te->speed += {f(k['filter_a'])} * (raw - e->speed);"]
    else:
        lines += ["\t(void)now;",
                  f"\te->speed = (e->started & 1) ? (e->position - e->prev) / {f(Ts)} : 0.0f;"]
    lines += ["\te->prev = e->position;", "\te->started |= 1;", "\treturn e->speed;", "}", ""]
    return "\n".join(lines)


def rust_code(name: str, sensor: dict[str, Any], Ts: float) -> str:
    k = constants(sensor, Ts)
    _, T = _ident(name)
    n = _num
    m = k["method"]
    lines = [f"/// The encoder's side: {k['title']}, its position and speed every {Ts:g} s ({encoders.SPEEDS[m]}).",
             "#[derive(Clone, Copy, Debug, Default)]",
             "#[allow(dead_code)] // the fields of the other kinds and speed methods",
             f"pub struct {T} {{",
             "    pub position: f32,", "    pub speed: f32,", "    prev: f32,", "    pll_angle: f32,", "    t_last: f32,", "    t_prev: f32,",
             "    count: i32,", "    turns: i32,", "    periods: i32,", "    timer_last: u16,", "    started: u8,", "    hall_last: u8,",
             "    edges: u8,", "    direction: i8,", "    last_angle: f32,", "}", "",
             f"const HALL_SECTOR: [i8; 8] = [{', '.join(_hall_table('-1'))}];", "",
             "/// atan2 in 0..2π with core only (no libm): a range-reduced polynomial, error below 1e-5 rad.",
             "fn angle_of(s: f32, c: f32) -> f32 {",
             "    let (ax, ay) = (if c < 0.0 { -c } else { c }, if s < 0.0 { -s } else { s });",
             "    if ax == 0.0 && ay == 0.0 {", "        return 0.0;", "    }",
             "    let (lo, hi) = if ax < ay { (ax, ay) } else { (ay, ax) };",
             "    let mut z = lo / hi;",
             "    let mut base = 0.0f32;",
             "    if z > 0.41421356 {", "        z = (z - 1.0) / (z + 1.0);", "        base = core::f32::consts::FRAC_PI_4;", "    }",
             "    let z2 = z * z;",
             "    let mut r = base + z * (1.0 + z2 * (-0.333333333 + z2 * (0.2 + z2 * (-0.142857143 + z2 * (0.111111111 + z2 * -0.0909090909)))));",
             "    if ax < ay {", "        r = core::f32::consts::FRAC_PI_2 - r;", "    }",
             "    if c < 0.0 {", "        r = core::f32::consts::PI - r;", "    }",
             "    if s < 0.0 {", "        r = 2.0 * core::f32::consts::PI - r;", "    }",
             "    if r >= 2.0 * core::f32::consts::PI {", "        r -= 2.0 * core::f32::consts::PI;", "    }",
             "    r", "}", "",
             f"impl {T} {{",
             "    pub const fn new() -> Self {",
             "        Self { position: 0.0, speed: 0.0, prev: 0.0, pll_angle: 0.0, t_last: 0.0, t_prev: 0.0, count: 0, turns: 0, periods: 0,",
             "               timer_last: 0, started: 0, hall_last: 0, edges: 0, direction: 0, last_angle: 0.0 }",
             "    }", "",
             "    pub fn from_count(&mut self, count: i32) {",
             "        self.count = count;",
             f"        self.position = count as f32 * {n(k['per_count'])};",
             "    }", "",
             "    pub fn from_timer16(&mut self, raw: u16) {",
             "        if self.started & 2 != 0 {",
             "            self.count = self.count.wrapping_add(raw.wrapping_sub(self.timer_last) as i16 as i32);",
             "        } else {",
             "            self.count = raw as i16 as i32;",
             "        }",
             "        self.timer_last = raw;",
             "        self.started |= 2;",
             "        self.from_count(self.count);",
             "    }", "",
             "    pub fn from_hall(&mut self, u: bool, v: bool, w: bool) {",
             "        let now = HALL_SECTOR[((u as usize) << 2) | ((v as usize) << 1) | (w as usize)];",
             "        if now < 0 {", "            return; // 000 or 111: a sensor fault", "        }",
             "        if self.started & 4 != 0 {",
             "            match (now as i32 - self.hall_last as i32 + 6) % 6 {",
             "                1 => self.count += 1,", "                5 => self.count -= 1,", "                _ => {}", "            }",
             "        } else {", "            self.count = now as i32;", "        }",
             "        self.hall_last = now as u8;", "        self.started |= 4;", "        self.from_count(self.count);", "    }", "",
             "    pub fn from_word(&mut self, word: u32, turns: i32) {",
             f"        let single = word as f32 * {n(k['word_scale'])};"]
    if k["multiturn"]:
        lines += [f"        self.position = (turns as f32 * 2.0 * core::f32::consts::PI + single) / {n(k['gear'])};"]
    else:
        lines += ["        let _ = turns;",
                  "        if self.started & 8 != 0 {",
                  "            if single - self.last_angle > core::f32::consts::PI {",
                  "                self.turns -= 1;",
                  "            } else if single - self.last_angle < -core::f32::consts::PI {",
                  "                self.turns += 1;",
                  "            }",
                  "        }",
                  "        self.last_angle = single;",
                  "        self.started |= 8;",
                  f"        self.position = (self.turns as f32 * 2.0 * core::f32::consts::PI + single) / {n(k['gear'])};"]
    lines += ["    }", "",
              "    pub fn from_sincos(&mut self, s: f32, c: f32) {",
              "        let a = angle_of(s, c);",
              "        if self.started & 16 != 0 {",
              "            if a - self.last_angle > core::f32::consts::PI {",
              "                self.periods -= 1;",
              "            } else if a - self.last_angle < -core::f32::consts::PI {",
              "                self.periods += 1;",
              "            }",
              "        } else if a > core::f32::consts::PI {",
              "            self.periods = -1; // the first reading: within half a period of zero",
              "        }",
              "        self.last_angle = a;",
              "        self.started |= 16;",
              f"        self.position = (self.periods as f32 * 2.0 * core::f32::consts::PI + a) / {n(k['periods'])};",
              "    }", "",
              "    /// sin/cos with the counter of the squared signals' edges (4 a period): any speed.",
              "    pub fn from_sincos_counted(&mut self, s: f32, c: f32, quarters: i32) {",
              "        let a = angle_of(s, c);",
              "        let coarse = quarters as f32 * core::f32::consts::FRAC_PI_2 + core::f32::consts::FRAC_PI_4;",
              "        let k = (coarse - a) / (2.0 * core::f32::consts::PI) + 0.5;",
              "        self.periods = if k >= 0.0 || k == (k as i32) as f32 { k as i32 } else { k as i32 - 1 };",
              "        self.last_angle = a;",
              "        self.started |= 16;",
              f"        self.position = (self.periods as f32 * 2.0 * core::f32::consts::PI + a) / {n(k['periods'])};",
              "    }", "",
              "    /// A captured edge: its time (s) and direction (+1, -1).",
              "    pub fn edge(&mut self, t: f32, direction: i8) {",
              "        if direction != self.direction {", "            self.edges = 0;", "        }",
              "        self.direction = direction;", "        self.t_prev = self.t_last;", "        self.t_last = t;",
              "        if self.edges < 2 {", "            self.edges += 1;", "        }", "    }", "",
              f"    /// Once every {Ts:g} s, after the position was updated: the speed.",
              "    pub fn sample(&mut self, now: f32) -> f32 {"]
    if m == "period":
        lines += [f"        if self.edges >= 2 && now - self.t_last < {n(k['timeout'])} {{",
                  "            let dt = self.t_last - self.t_prev;",
                  f"            let mut v = if dt > 0.0 {{ self.direction as f32 * {n(k['resolution'])} / dt }} else {{ 0.0 }};",
                  "            let since = now - self.t_last;",
                  "            if since > dt {",
                  f"                v = self.direction as f32 * {n(k['resolution'])} / since;",
                  "            }",
                  "            self.speed = v;",
                  "        } else {",
                  "            self.speed = 0.0;",
                  "        }"]
    elif m == "pll":
        bw = k["bw"]
        lines += ["        let _ = now;",
                  "        if self.started & 1 == 0 {", "            self.pll_angle = self.position;", "        }",
                  "        let err = self.position - self.pll_angle;",
                  f"        self.speed += {n(bw * bw * Ts)} * err;",
                  f"        self.pll_angle += (self.speed + {n(2 * bw)} * err) * {n(Ts)};"]
    elif m == "filtered":
        lines += ["        let _ = now;",
                  f"        let raw = if self.started & 1 != 0 {{ (self.position - self.prev) / {n(Ts)} }} else {{ 0.0 }};",
                  f"        self.speed += {n(k['filter_a'])} * (raw - self.speed);"]
    else:
        lines += ["        let _ = now;",
                  f"        self.speed = if self.started & 1 != 0 {{ (self.position - self.prev) / {n(Ts)} }} else {{ 0.0 }};"]
    lines += ["        self.prev = self.position;", "        self.started |= 1;", "        self.speed", "    }", "}", ""]
    return "\n".join(lines)


def typescript_code(name: str, sensor: dict[str, Any], Ts: float) -> str:
    k = constants(sensor, Ts)
    _, T = _ident(name)
    if T[0].isdigit():
        T = "E" + T
    n = lambda v: _num(v, 17)                       # noqa: E731
    m = k["method"]
    lines = [f"/** The encoder's side: {k['title']}, its position and speed every {Ts:g} s ({encoders.SPEEDS[m]}). */",
             f"export class {T} {{",
             "  position = 0;", "  speed = 0;",
             "  private prev = 0; private pllAngle = 0; private tLast = 0; private tPrev = 0; private count = 0; private turns = 0;",
             "  private periods = 0; private timerLast = 0; private started = 0; private hallLast = 0; private edges = 0;",
             "  private direction = 0; private lastAngle = 0;",
             f"  private static readonly HALL_SECTOR = [{', '.join(_hall_table('-1'))}];", "",
             "  fromCount(count: number): void {",
             "    this.count = count;",
             f"    this.position = count * {n(k['per_count'])};", "  }", "",
             "  fromTimer16(raw: number): void {",
             "    if (this.started & 2) this.count += ((((raw - this.timerLast) & 0xffff) << 16) >> 16);",
             "    else this.count = (raw << 16) >> 16;",
             "    this.timerLast = raw & 0xffff;",
             "    this.started |= 2;",
             "    this.fromCount(this.count);", "  }", "",
             "  fromHall(u: boolean, v: boolean, w: boolean): void {",
             f"    const now = {T}.HALL_SECTOR[(u ? 4 : 0) | (v ? 2 : 0) | (w ? 1 : 0)];",
             "    if (now < 0) return;                       // 000 or 111: a sensor fault",
             "    if (this.started & 4) {",
             "      const step = (now - this.hallLast + 6) % 6;",
             "      if (step === 1) this.count++;",
             "      else if (step === 5) this.count--;",
             "    } else this.count = now;",
             "    this.hallLast = now;", "    this.started |= 4;", "    this.fromCount(this.count);", "  }", "",
             "  fromWord(word: number, turns: number): void {",
             f"    const single = word * {n(k['word_scale'])};"]
    if k["multiturn"]:
        lines += [f"    this.position = (turns * 2 * Math.PI + single) / {n(k['gear'])};"]
    else:
        lines += ["    void turns;",
                  "    if (this.started & 8) {",
                  "      if (single - this.lastAngle > Math.PI) this.turns--;",
                  "      else if (single - this.lastAngle < -Math.PI) this.turns++;",
                  "    }",
                  "    this.lastAngle = single;", "    this.started |= 8;",
                  f"    this.position = (this.turns * 2 * Math.PI + single) / {n(k['gear'])};"]
    lines += ["  }", "",
              "  fromSincos(s: number, c: number): void {",
              "    let a = Math.atan2(s, c);",
              "    if (a < 0) a += 2 * Math.PI;",
              "    if (this.started & 16) {",
              "      if (a - this.lastAngle > Math.PI) this.periods--;",
              "      else if (a - this.lastAngle < -Math.PI) this.periods++;",
              "    } else if (a > Math.PI) this.periods = -1;   // the first reading: within half a period of zero",
              "    this.lastAngle = a;", "    this.started |= 16;",
              f"    this.position = (this.periods * 2 * Math.PI + a) / {n(k['periods'])};", "  }", "",
              "  /** sin/cos with the counter of the squared signals' edges (4 a period): any speed. */",
              "  fromSincosCounted(s: number, c: number, quarters: number): void {",
              "    let a = Math.atan2(s, c);",
              "    if (a < 0) a += 2 * Math.PI;",
              "    this.periods = Math.floor((quarters * Math.PI / 2 + Math.PI / 4 - a) / (2 * Math.PI) + 0.5);",
              "    this.lastAngle = a;", "    this.started |= 16;",
              f"    this.position = (this.periods * 2 * Math.PI + a) / {n(k['periods'])};", "  }", "",
              "  /** A captured edge: its time (s) and direction (+1, -1). */",
              "  edge(t: number, direction: number): void {",
              "    if (direction !== this.direction) this.edges = 0;",
              "    this.direction = direction;", "    this.tPrev = this.tLast;", "    this.tLast = t;",
              "    if (this.edges < 2) this.edges++;", "  }", "",
              f"  /** Once every {Ts:g} s, after the position was updated: the speed. */",
              "  sample(now: number): number {"]
    if m == "period":
        lines += [f"    if (this.edges >= 2 && now - this.tLast < {n(k['timeout'])}) {{",
                  "      const dt = this.tLast - this.tPrev;",
                  f"      let v = dt > 0 ? this.direction * {n(k['resolution'])} / dt : 0;",
                  "      const since = now - this.tLast;",
                  f"      if (since > dt) v = this.direction * {n(k['resolution'])} / since;",
                  "      this.speed = v;",
                  "    } else this.speed = 0;"]
    elif m == "pll":
        bw = k["bw"]
        lines += ["    void now;",
                  "    if (!(this.started & 1)) this.pllAngle = this.position;",
                  "    const err = this.position - this.pllAngle;",
                  f"    this.speed += {n(bw * bw * Ts)} * err;",
                  f"    this.pllAngle += (this.speed + {n(2 * bw)} * err) * {n(Ts)};"]
    elif m == "filtered":
        lines += ["    void now;",
                  f"    const raw = this.started & 1 ? (this.position - this.prev) / {n(Ts)} : 0;",
                  f"    this.speed += {n(k['filter_a'])} * (raw - this.speed);"]
    else:
        lines += ["    void now;",
                  f"    this.speed = this.started & 1 ? (this.position - this.prev) / {n(Ts)} : 0;"]
    lines += ["    this.prev = this.position;", "    this.started |= 1;", "    return this.speed;", "  }", "}", ""]
    return "\n".join(lines)


CODE = {"rust": rust_code, "typescript": typescript_code, "c": c_code}
