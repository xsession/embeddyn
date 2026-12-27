"""The firmware for the other end of a RealBoard: an Arduino sketch that prints and reads its lines, written from the names and their pins.

``= A0``, ``= A0 * 0.0049 - 0.5``   an analogue input, times and plus what makes a unit of it
``= D7``                            a digital input; as something that is taken, an output (on above half its range)
``= pwm 9``                         a pulse width, from none at the low end of the range to full at the high end
``= servo 10``                      an RC servo in degrees

The board gives the safe values itself when it has heard nothing for ``LIMIT`` ms: a cable that is pulled out stops the machine.
"""
from __future__ import annotations

import re
from typing import Any

from .names import NUMBER, Given, NamesError, Taken, gives, takes

LIMIT = 500
_INPUT = re.compile(rf"(A|D)(\d+)\s*(?:\*\s*({NUMBER}))?\s*(?:([-+])\s*({NUMBER}))?$")
_OUTPUT = re.compile(r"(?:(pwm|servo)\s*|D)(\d+)$", re.I)


def _number(value: float) -> str:
    text = f"{value:.9g}"
    return text + ("f" if re.search(r"[.e]", text) else ".0f")


def _reads(row: Given) -> tuple[str, str]:
    m = _INPUT.match(row.where)
    if not m:
        raise NamesError(f"{row.name}: write its pin, as in {row.name} = A0 * 0.0049 or = D7" + (f" (not {row.where!r})" if row.where else ""))
    pin = f"A{m[2]}" if m[1] == "A" else m[2]
    text = f"analogRead({pin})" if m[1] == "A" else f"digitalRead({pin})"
    if m[3]:
        text += f" * {_number(float(m[3]))}"
    if m[5]:
        text += f" {m[4]} {_number(abs(float(m[5])))}" if float(m[5]) >= 0 else f" {'+' if m[4] == '-' else '-'} {_number(-float(m[5]))}"
    return "" if m[1] == "A" else f"  pinMode({pin}, INPUT_PULLUP);\n", text


def _writes(row: Taken) -> tuple[str, str, str]:
    """(global, setup, what follows a new value)"""
    m = _OUTPUT.match(row.where)
    if not m:
        raise NamesError(f"{row.name}: write its pin, as in {row.name} 0..100 safe 0 = pwm 9, = servo 10 or = D7" + (f" (not {row.where!r})" if row.where else ""))
    if not row.ready:
        raise NamesError(f"{row.name} needs its range, as in {row.name} 0..100 safe 0")
    pin, kind = m[2], (m[1] or "D").lower()
    if kind == "servo":
        return f"Servo servo_{row.name};\n", f"  servo_{row.name}.attach({pin});\n", f"servo_{row.name}.write((int)(v + 0.5f));"
    if kind == "pwm":
        return "", f"  pinMode({pin}, OUTPUT);\n", f"analogWrite({pin}, (int)((v - {_number(row.low)}) * 255.0f / {_number(row.high - row.low)} + 0.5f));"
    return "", f"  pinMode({pin}, OUTPUT);\n", f"digitalWrite({pin}, v > {_number((row.low + row.high) / 2)} ? HIGH : LOW);"


def sketch(given: str, taken: str, baud: Any = 115200, every_ms: int = 20, title: str = "") -> str:
    inputs, outputs = gives(given), takes(taken)
    if not inputs and not outputs:
        raise NamesError("name what the board gives and takes first")
    reads, writes = [(r, *_reads(r)) for r in inputs], [(r, *_writes(r)) for r in outputs]
    pins = [re.sub(r"\W|^(pwm|servo|D)", "", r.where.split("*")[0].split("+")[0].split(" - ")[0], flags=re.I) for r in (*inputs, *outputs)]
    twice = sorted({p for p in pins if pins.count(p) > 1})
    if twice:
        raise NamesError(f"pin {', '.join(twice)} is used twice")
    servo = any("Servo" in w[1] for w in writes)
    out = [f"// {title or 'A real board in an embeddyn run'}: it prints its inputs as name=value and does what such lines tell it.\n"
           "// Written by embeddyn (Hardware workspace). Any Arduino core can build it.\n"]
    if servo:
        out.append("#include <Servo.h>\n")
    out.append(f"\nconst unsigned long EVERY = {int(every_ms)};      // ms between two lines\n"
               f"const unsigned long LIMIT = {LIMIT};     // ms without a command: the safe values\n\n")
    out += [w[1] for w in writes]
    for row, _, _, act in writes:
        out.append(f"void put_{row.name}(float v) {{               // {row.low:g} to {row.high:g}{' ' + row.unit if row.unit else ''}, safe: {row.safe:g}\n"
                   f"  if (!(v >= {_number(row.low)})) v = {_number(row.low)};\n  if (v > {_number(row.high)}) v = {_number(row.high)};\n  {act}\n}}\n")
    out.append("\nvoid safe() {\n" + "".join(f"  put_{r.name}({_number(r.safe)});\n" for r in outputs) + "}\n")
    out.append("""
char line[160];
unsigned int length = 0;
unsigned long printed = 0, commanded = 0;
bool stopped = true;

void obey(char *name, float value) {
""")
    for row in outputs:
        out.append(f"  if (!strcmp(name, \"{row.name}\")) {{ put_{row.name}(value); commanded = millis(); stopped = false; }}\n")
    out.append("""  if (!strcmp(name, "ping")) { Serial.print("pong="); Serial.println((long)value); }
}

void understand() {                         // name=value name=value ...
  for (char *word = strtok(line, " ,;"); word; word = strtok(0, " ,;")) {
    char *is = strchr(word, '=');
    if (!is || !is[1]) continue;
    *is = 0;
    obey(word, atof(is + 1));
  }
}

void setup() {
""")
    out.append(f"  Serial.begin({int(float(baud))});\n" + "".join(w[2] for w in writes) + "".join(r[1] for r in reads) + "  safe();\n}\n")
    out.append("""
void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\\n') { line[length] = 0; understand(); length = 0; }
    else if (length < sizeof(line) - 1) line[length++] = c;
    else length = 0;                        // too long: not one of ours
  }
  if (!stopped && millis() - commanded > LIMIT) { safe(); stopped = true; }
  if (millis() - printed >= EVERY) {
    printed = millis();
""")
    for row, _, text in reads:
        out.append(f"    Serial.print(\"{row.name}=\"); Serial.print({text}, 4); Serial.print(' ');\n" if "*" in text or "+" in text or " - " in text
                   else f"    Serial.print(\"{row.name}=\"); Serial.print({text}); Serial.print(' ');\n")
    out.append("    Serial.println(\"pong=0\");              // embeddyn measures the way there and back with it\n  }\n}\n")
    return "".join(out)
