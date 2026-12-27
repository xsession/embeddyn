"""A cooling fin as 60 slices: heat goes in at one end, along the aluminium, and from its surface into the air.
Shows how a program talks with embeddyn (../engine.py). Needs nothing but Python."""
import sys

LENGTH, WIDE, THICK = 0.06, 0.010, 0.002                   # m
CONDUCTS, STORES, AIR, AMBIENT = 205.0, 2700 * 900.0, 200.0, 25.0      # W/mK, J/m³K, W/m²K (a fan blows), °C
SLICES = 60
dx, area = LENGTH / SLICES, WIDE * THICK
between, out, heat = CONDUCTS * area / dx, AIR * 2 * (WIDE + THICK) * dx, STORES * area * dx     # W/K, W/K, J/K
longest = 0.4 * heat / (2 * between + out)                 # s, a step that stays stable
rod, now = [AMBIENT] * SLICES, 0.0


def go(seconds, power):
    global rod
    steps = max(1, int(seconds / longest) + 1)
    k = seconds / steps / heat
    for _ in range(steps):
        flow = [power, *(between * (a - b) for a, b in zip(rod, rod[1:])), 0.0]
        rod = [t + k * (flow[i] - flow[i + 1] - out * (t - AMBIENT)) for i, t in enumerate(rod)]


for line in sys.stdin:
    word, *numbers = line.split()
    if word == "stop":
        break
    if word == "step":
        until, power = map(float, numbers)
        go(until - now, power)
        now = until
    print(rod[0], rod[-1], flush=True)
