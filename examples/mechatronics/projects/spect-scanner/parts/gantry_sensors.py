"""The sensors of the gantry, and how its heads are mounted.

``shift_a`` and ``shift_b`` (mm) are how far a head sits off its place, across the patient: a mounting error that no sensor of
the gantry sees. The camera does; the calibration with a point source finds it.
"""
import math

COUNTS = 655360                                                  # of the motor's encoder in one turn of the gantry


class GantrySensors:
    inputs = ("angle", "radius_a", "radius_b")
    outputs = ("encoder", "home", "volts_a", "volts_b", "shift_a", "shift_b")
    units = {"angle": "rad", "radius_a": "m", "radius_b": "m", "volts_a": "V", "volts_b": "V", "shift_a": "mm", "shift_b": "mm"}
    states = ()

    def __init__(self, shift_a: float = 0.0, shift_b: float = 0.0, start_angle: float = -0.06):
        self.shift = float(shift_a), float(shift_b)
        self.start = float(start_angle)                          # the encoder counts from where it was switched on

    def initial_state(self):
        return []

    def derivatives(self, t, x, u):
        return []

    def output(self, t, x, u):
        return {"encoder": math.floor((u["angle"] - self.start) / (2 * math.pi) * COUNTS), "home": 1.0 if u["angle"] >= 0 else 0.0,
                "volts_a": u["radius_a"] / 0.2, "volts_b": u["radius_b"] / 0.2, "shift_a": self.shift[0], "shift_b": self.shift[1]}
