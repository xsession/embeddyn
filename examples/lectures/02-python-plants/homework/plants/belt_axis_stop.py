"""Lecture 2 homework — the starter plant: the belt axis of the lecture with an end of travel that is not modelled yet.

The carriage's travel ends at ``stroke`` (m) against a rubber buffer of ``stop_stiffness`` (N/m) and ``stop_damping``
(N·s/m). TODO (see ../README.md):

1. ``_stop_force``: the buffer's force on the carriage. It pushes back while the carriage is past the stroke, and it
   never pulls (a buffer does not stick to the carriage).
2. ``at_stop`` in ``output``: 1.0 while the carriage touches the buffer, else 0.0.
3. ``step_limit``: the buffer is far stiffer than anything else here. Set the substep it needs, in seconds, from the
   buffer's stiffness and the moving mass.
"""
import math


class BeltAxis:
    """Duty (−1..1) of the supply in, the carriage's position (m) and velocity (m/s) and the motor's current out."""

    inputs = ("duty", "force")
    outputs = ("position", "velocity", "current", "voltage", "motor_force", "power", "at_stop")
    states = ("current", "position", "velocity")

    def __init__(self, voltage=24.0, resistance=1.2, inductance=5e-4, kt=0.05, pulley_radius=0.01,
                 rotor_inertia=1e-5, mass=0.8, friction=2.0, coulomb=1.5,
                 stroke=0.25, stop_stiffness=1e7, stop_damping=4000.0):
        if min(resistance, inductance, kt, pulley_radius, mass) <= 0:
            raise ValueError("resistance, inductance, kt, pulley radius and mass must be above 0")
        self.v, self.r, self.l = voltage, resistance, inductance
        self.kf = kt / pulley_radius                            # N per A, V per m/s
        self.m = mass + rotor_inertia / pulley_radius ** 2      # the rotor seen from the carriage
        self.b, self.fc = friction, coulomb
        self.stroke, self.ks, self.cs = stroke, stop_stiffness, stop_damping
        self.step_limit = None                                  # TODO 3: the substep the buffer needs (s)

    def initial_state(self):
        return [0.0, 0.0, 0.0]

    def _volts(self, u):
        return max(-1.0, min(1.0, u.get("duty", 0.0))) * self.v

    def _stop_force(self, x):
        """The buffer's force on the carriage (N, negative: back towards 0)."""
        return 0.0                                              # TODO 1

    def _accel(self, x, u):
        _, _, v = x
        force = self.kf * x[0] - self.b * v - self.fc * math.tanh(v / 0.01) - u.get("force", 0.0) + self._stop_force(x)
        return force / self.m

    def derivatives(self, t, x, u):
        i, _, v = x
        return [(self._volts(u) - self.r * i - self.kf * v) / self.l, v, self._accel(x, u)]

    def _coil(self, x, u, h):
        steady = (self._volts(u) - self.kf * x[2]) / self.r
        return [steady + (x[0] - steady) * math.exp(-h * self.r / self.l), x[1], x[2]]

    def integrate(self, t, x, h, u):
        """Half the coil exactly, the carriage by RK4 with the current held, the other half."""
        def held(tt, xx):
            return [0.0, xx[2], self._accel(xx, u)]
        x = self._coil(x, u, h / 2)
        k1 = held(t, x)
        k2 = held(t + h / 2, [a + h / 2 * b for a, b in zip(x, k1)])
        k3 = held(t + h / 2, [a + h / 2 * b for a, b in zip(x, k2)])
        k4 = held(t + h, [a + h * b for a, b in zip(x, k3)])
        x = [a + h / 6 * (b1 + 2 * b2 + 2 * b3 + b4) for a, b1, b2, b3, b4 in zip(x, k1, k2, k3, k4)]
        return self._coil(x, u, h / 2)

    def output(self, t, x, u):
        volts = self._volts(u)
        return {"position": x[1], "velocity": x[2], "current": x[0], "voltage": volts,
                "motor_force": self.kf * x[0], "power": volts * x[0],
                "at_stop": 0.0}                                 # TODO 2
