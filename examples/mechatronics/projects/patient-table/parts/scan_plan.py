"""The scanner that sends the table where it is needed: the next place as soon as the table has been at rest for a while."""
from __future__ import annotations

from typing import Mapping

from embeddyn.mechatronics.adapters.engine import Engine


class ScanPlan(Engine):
    """``places``: "height travel speed; ..." in mm and mm/s. ``wait``: s at each place. After a fault it sends nothing more, also not after a reset."""
    inputs = ("state", "fault")
    outputs = ("order", "height", "travel", "speed")
    units = {"height": "mm", "travel": "mm", "speed": "mm/s"}

    def __init__(self, places: str = "", wait: float = 0.8, begin: float = 0.4) -> None:
        self.places = [tuple(float(v) for v in place.split()) for place in places.split(";") if place.strip()]
        if any(len(place) != 3 for place in self.places):
            raise ValueError(f"places: three numbers for each, height travel speed; not {places!r}")
        self.over = False
        self.wait, self.next, self.sent, self.now = float(wait), float(begin), 0, (600.0, 0.0, 100.0)

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        self.over |= values["fault"] != 0                        # from then on a person decides
        if values["state"] != 1:                                 # it moves
            self.next = max(self.next, now + self.wait)
        elif not self.over and now >= self.next and self.sent < len(self.places):
            self.now = self.places[self.sent]
            self.sent += 1
            self.next = now + self.wait
        return dict(zip(self.outputs, (self.sent, *self.now)))
