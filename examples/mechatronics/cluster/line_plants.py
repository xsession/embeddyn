"""Plants of the cluster example: one conveyor line (drive speed and belt load) and its PI speed controller."""
from __future__ import annotations


class ConveyorLine:
    inputs = ("command", "load")
    outputs = ("speed", "current")
    states = ("speed", "integral")

    def __init__(self, time_constant=0.08, gain=1.0, load_gain=0.3, current_per_speed=0.4):
        self.tau, self.gain, self.load_gain, self.kc = time_constant, gain, load_gain, current_per_speed

    def initial_state(self):
        return [0.0, 0.0]

    def derivatives(self, t, x, u):
        speed = x[0]
        return [(self.gain * u["command"] - self.load_gain * u["load"] - speed) / self.tau, speed]

    def output(self, t, x, u):
        return {"speed": x[0], "current": self.kc * x[0] + 0.5 * u["load"]}


class Supervisor:
    """PI speed controllers for four lines, run as one plant: commands from the speed errors."""
    inputs = ("speed1", "speed2", "speed3", "speed4")
    outputs = ("command1", "command2", "command3", "command4", "total_error")
    states = ("i1", "i2", "i3", "i4")

    def __init__(self, lines=4, kp=0.8, ki=6.0, target=2.0):
        self.lines, self.kp, self.ki, self.target = min(4, int(lines)), kp, ki, target

    def initial_state(self):
        return [0.0] * self.lines

    def derivatives(self, t, x, u):
        return [self.target - u[f"speed{i}"] for i in range(1, self.lines + 1)]

    def output(self, t, x, u):
        result = {}
        total = 0.0
        for i in range(1, self.lines + 1):
            error = self.target - u[f"speed{i}"]
            total += abs(error)
            result[f"command{i}"] = self.kp * error + self.ki * x[i - 1]
        result["total_error"] = total
        return result
