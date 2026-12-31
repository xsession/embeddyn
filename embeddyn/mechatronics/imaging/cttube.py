"""What makes the X-rays: high voltage, filament, turning anode, their heat, and arcs.

Four states are enough for a program that controls them: the voltage (a capacitor that an inverter fills and the tube's current empties),
the filament's temperature (which alone sets the current), the anode's speed and heat, and from the heat the place of the focal spot.
The line ``xray`` goes to the inverter itself: without it there is no voltage, whatever a program wants.

No maker publishes such numbers. All of them are chosen: 1 nF, 2 A of the inverter, 0.25 s of the filament, 1.2 s to start the anode.
"""
from __future__ import annotations

import math

BOLTZMANN, WORK = 8.617e-5, 4.5                                   # eV/K, eV for tungsten
HOT = 2400.0                                                     # K, at 5 A, where the tube gives 200 mA
CAPACITY, INVERTER = 1e-9, 2.0                                   # F, A
STORE, COOLING = 5.3e6, 25e3                                     # J of a hot anode (7.5 MHU), W it gives away then
ANODE = 150.0                                                    # turns/s
ARC = 1e-3                                                       # s without voltage after an arc


def current_of(heating: float) -> float:
    """mA in the long run for a heating current in A"""
    t = HOT * (max(heating, 0.0) / 5.0) ** (2 / 2.8)
    return 0.0 if t < 1000 else 200 * (t / HOT) ** 2 * math.exp(-WORK / BOLTZMANN * (1 / t - 1 / HOT))


class Tube:
    def __init__(self, heat: float = 0.05) -> None:
        self.kv = self.ma = self.anode = 0.0
        self.kelvin = 1500.0
        self.heat = heat                                         # part of STORE
        self.dark = 0.0                                          # s until the voltage may come back after an arc
        self.arcs = 0

    def arc(self) -> None:
        self.kv, self.dark = 0.0, ARC
        self.arcs += 1

    def step(self, dt: float, xray: bool, kv: float, heating: float, spin: bool) -> tuple[float, float]:
        """``kv``: what the inverter aims at. Gives (mA s, kV) of this piece of time."""
        self.kelvin += dt * 50 / 0.0146 * ((heating / 5) ** 2 * (self.kelvin / HOT) ** 1.2 - (self.kelvin / HOT) ** 4)
        self.anode += (((ANODE if spin else 0.0) - self.anode) * dt / (0.4 if spin else 20.0))
        t = self.kelvin
        emission = 0.0 if t < 1000 else 200 * (t / HOT) ** 2 * math.exp(-WORK / BOLTZMANN * (1 / t - 1 / HOT))
        before = self.kv
        self.ma = emission * min(1.0, (self.kv / 20) ** 1.5) * (max(self.kv, 1.0) / 120) ** 0.05        # space charge holds a little back
        if self.dark > 0:
            self.dark -= dt
            self.kv = self.ma = 0.0
        else:
            aim = kv if xray else 0.0
            wanted = CAPACITY * (aim - self.kv) * 1e3 / dt + self.ma * 1e-3          # A to be there after this piece
            self.kv = max(0.0, self.kv + (min(max(wanted, 0.0), INVERTER if xray else 0.0) - self.ma * 1e-3) * dt / CAPACITY / 1e3)
        middle = (before + self.kv) / 2
        amount = self.ma * dt if middle > 0 else 0.0
        self.heat += (middle * amount - COOLING * self.heat * dt) / STORE
        return amount, middle

    @property
    def shift(self) -> float:
        """mm: the hot anode's stem moves the focal spot along the axis"""
        return 0.5 * self.heat
