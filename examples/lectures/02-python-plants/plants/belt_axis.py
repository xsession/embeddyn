"""Lecture 2: a belt-driven linear axis written as an embeddyn python plant.

A DC motor turns a pulley of radius r; a toothed belt pulls a carriage. The belt is stiff, so motor and carriage move
as one body with the rotor's inertia reflected to the carriage (J / r²). The coil's current and the carriage's position
and velocity are the states:

    L di/dt = duty · V − R i − kf v            (kf = kt / r: N/A, and the back-EMF in V·s/m)
    m dv/dt = kf i − b v − Fc tanh(v / v0) − F (F: an outside force against the motion)

Only the standard library, so ``embeddyn mechatronics fmu-export`` can pack it into an FMU.
"""
import math


class BeltAxis:
    """Duty (−1..1) of the supply in, the carriage's position (m) and velocity (m/s) and the motor's current out."""

    inputs = ("duty", "force")                                  # read every macro step, held over it
    outputs = ("position", "velocity", "current", "voltage", "motor_force", "power")
    states = ("current", "position", "velocity")                # what initial_state and derivatives return

    def __init__(self, voltage=24.0, resistance=1.2, inductance=5e-4, kt=0.05, pulley_radius=0.01,
                 rotor_inertia=1e-5, mass=0.8, friction=2.0, coulomb=1.5):
        if min(resistance, inductance, kt, pulley_radius, mass) <= 0:
            raise ValueError("resistance, inductance, kt, pulley radius and mass must be above 0")
        self.v, self.r, self.l = voltage, resistance, inductance
        self.kf = kt / pulley_radius                            # N per A, V per m/s
        self.m = mass + rotor_inertia / pulley_radius ** 2      # the rotor seen from the carriage
        self.b, self.fc = friction, coulomb

    def initial_state(self):
        return [0.0, 0.0, 0.0]

    def _volts(self, u):
        return max(-1.0, min(1.0, u.get("duty", 0.0))) * self.v

    def _accel(self, x, u):
        _, _, v = x
        force = self.kf * x[0] - self.b * v - self.fc * math.tanh(v / 0.01) - u.get("force", 0.0)
        return force / self.m

    def derivatives(self, t, x, u):
        i, _, v = x
        return [(self._volts(u) - self.r * i - self.kf * v) / self.l, v, self._accel(x, u)]

    def _coil(self, x, u, h):
        """The current exactly over h, the back-EMF held: it relaxes towards (V − kf v) / R with L/R."""
        steady = (self._volts(u) - self.kf * x[2]) / self.r
        return [steady + (x[0] - steady) * math.exp(-h * self.r / self.l), x[1], x[2]]

    def integrate(self, t, x, h, u):
        """One substep of the adapter: half the coil exactly, the carriage by RK4 with the current held, the other half.
        The coil's L/R (0.42 ms) is then no limit on h; the slow mechanics set it."""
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
                "motor_force": self.kf * x[0], "power": volts * x[0]}
