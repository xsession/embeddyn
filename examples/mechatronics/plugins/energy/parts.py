"""The power meter."""


class PowerMeter:
    """Voltage times current, and both added up since the start."""
    inputs = ("voltage", "current")
    outputs = ("power", "energy", "charge")
    states = ("energy", "charge")
    units = {"voltage": "V", "current": "A", "power": "W", "energy": "J", "charge": "C"}

    def initial_state(self):
        return [0.0, 0.0]

    def derivatives(self, t, x, u):
        return [u.get("voltage", 0.0) * u.get("current", 0.0), u.get("current", 0.0)]

    def output(self, t, x, u):
        return {"power": u.get("voltage", 0.0) * u.get("current", 0.0), "energy": x[0], "charge": x[1]}
