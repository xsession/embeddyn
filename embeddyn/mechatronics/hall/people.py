"""The people of the hall: when their shifts are there, and what makes a person more than a number.

A group whose plan says nothing about its people is only counted. If it says one thing (a way to walk, a break, how much work differs, tiredness, learning,
absence, mistakes), it is made of single persons: each is somewhere, has a pace, knows some jobs, goes to breaks, and stops when the shift ends.

Mistakes are more frequent later in the day: 15.2 % more in the afternoon and 27.9 % more at night than in the morning, as Folkard and Lombardi found it for
accidents at work. That it is the same for mistakes at a machine is an assumption."""
from __future__ import annotations

import math
import random
from bisect import bisect_right
from collections import deque
from typing import TYPE_CHECKING, Any, Callable, Iterator

from .plan import DAY, DAYS, HUMAN, WEEK

if TYPE_CHECKING:
    from .run import Clock

LATE, NIGHT = 1.152, 1.279                                             # mistakes from 14:00 and from 22:00, against the morning
GRACE = 600.0                                                          # what is done in ten minutes is finished before a break or the end of a shift


# -- shifts ----------------------------------------------------------------------------------------------------------------------------------------
class Duty:
    """The shifts of a group in time, without holidays. A shift that begins on the evening before a holiday is worked to its end."""

    def __init__(self, plan: dict[str, Any], names: list[str]) -> None:
        self.free = frozenset(plan.get("holidays") or ())
        self.rows = [(name, DAYS.index(day) * DAY, plan["shifts"][name]) for name in names for day in plan["shifts"][name]["days"]]
        cuts = {0.0}
        for _, day, shift in self.rows:
            for t in (shift["from"], shift["to"], *(v for rest in shift.get("breaks") or () for v in rest)):
                cuts.add((day + t) % WEEK)
        self.cuts = sorted(cuts)

    def at(self, t: float) -> list[tuple[str, float, dict[str, Any], bool]]:
        """(name, midnight before it began, shift, whether it has a break now) of the shifts that are there."""
        out = []
        for name, day, shift in self.rows:
            midnight = day + math.floor((t - day - shift["from"]) / WEEK) * WEEK
            if t < midnight + shift["to"] and int(midnight // DAY) not in self.free:
                out.append((name, midnight, shift, any(a <= t - midnight < b for a, b in shift.get("breaks") or ())))
        return out

    def next(self, t: float) -> float:
        """The next moment at which something of this can change."""
        week, rest = divmod(t, WEEK)
        n = bisect_right(self.cuts, rest)
        return week * WEEK + (self.cuts[n] if n < len(self.cuts) else WEEK)

    def spans(self, breaks: bool) -> Iterator[tuple[float, float]]:
        """All spans of work from time 0 on, by their begin, for ever. ``breaks``: these are cut out."""
        week = []
        for _, day, shift in self.rows:
            begin = shift["from"]
            for a, b in (shift.get("breaks") or ()) if breaks else ():
                week.append((day + begin, day + a, day))
                begin = b
            week.append((day + begin, day + shift["to"], day))
        week.sort()
        k = -1
        while True:
            for a, b, day in week:
                if b + k * WEEK > 0 and a < b and int((day + k * WEEK) // DAY) not in self.free:
                    yield max(0.0, a + k * WEEK), b + k * WEEK
            k += 1

    def hours(self, end: float) -> float:
        """Hours of shifts until ``end``, with their breaks; two at the same time count twice."""
        total = 0.0
        for a, b in self.spans(False):
            if a >= end + DAY:                                         # a day more: at time 0 the spans that are cut are not in order
                return total / 3600
            total += max(0.0, min(b, end) - a)
        return total / 3600

    def after(self, hours: float) -> float:
        """The moment at which somebody was there for so many hours."""
        if hours <= 0:
            return 0.0
        left, seen = hours * 3600, 0.0
        for a, b in self.spans(True):
            a = max(a, seen)
            if b <= a:
                continue
            if left <= b - a + 1e-6:
                return a + left
            left, seen = left - (b - a), b
        return math.inf

    def share(self) -> float:
        """The share of a week without holidays in which somebody is there."""
        total = seen = 0.0
        whole = Duty.__new__(Duty)
        whole.free, whole.rows, whole.cuts = frozenset(), self.rows, self.cuts
        for a, b in whole.spans(True):
            if a >= 2 * WEEK:
                break
            a, b = max(a, seen, WEEK), min(b, 2 * WEEK)
            if b > a:
                total, seen = total + b - a, b
        return total / WEEK


def there(plan: dict[str, Any], names: list[str]) -> Callable[[float], int]:
    """How many of the named shifts are at work at ``t``, those in a break too."""
    duty = Duty(plan, names)
    return lambda t: len(duty.at(t))


# -- persons ---------------------------------------------------------------------------------------------------------------------------------------
class Person:
    __slots__ = ("shift", "number", "pace", "place", "busy", "since", "midnight", "plan", "done")

    def __init__(self, shift: str, number: int, pace: float, place: list[float]) -> None:
        self.shift, self.number, self.pace, self.place = shift, number, pace, place
        self.busy, self.since, self.midnight, self.plan, self.done = False, 0.0, -math.inf, {}, {}


def way(a: list[float], b: list[float]) -> float:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


class Crew:
    """A group. Who waits for people waits in one line; the nearest who are free come."""

    def __init__(self, clock: "Clock", plan: dict[str, Any], group: dict[str, Any], seed: int) -> None:
        self.clock, self.group, self.duty, self.seed = clock, group, Duty(plan, group["shifts"]), seed
        self.human = any(group[k] for k in HUMAN) or any(plan["shifts"][s]["breaks"] for s in group["shifts"])
        self.busy, self.spent, self._from, self.line = 0, 0.0, 0.0, deque()
        self._until, self._on, self._here = -1.0, [], []
        self.chance = random.Random(f"{seed}/{group['name']}")
        self.told = {"walked": 0.0, "walks": 0.0, "turns": 0, "absent": 0, "errors": 0, "slips": 0}
        self.persons: dict[str, list[Person]] = {}
        if self.human:
            wide = math.sqrt(math.log(1 + group["differ"] ** 2))
            for shift in group["shifts"]:
                self.persons[shift] = [Person(shift, n, math.exp(self.chance.gauss(0, wide)) if wide else 1.0, group["at"]) for n in range(group["count"])]

    # -- who is here --------------------------------------------------------------------------------------------------------------------------------
    def _look(self) -> None:
        t = self.clock.now
        if t < self._until:
            return
        self._on, self._until, self._here = self.duty.at(t), self.duty.next(t), []
        if not self.human:
            return
        for name, midnight, shift, rests in self._on:
            for person in self.persons[name]:
                if person.midnight != midnight:                         # a new shift: it comes from the door, or it does not
                    person.midnight, person.place, person.plan = midnight, self.group["at"], shift
                    self.told["turns"] += 1
                    ill = self.group["absent"] and random.Random(f"{self.seed}/{self.group['name']}/{name}/{person.number}/{midnight}").random() < self.group["absent"]
                    if ill:
                        self.told["absent"] += 1
                        person.plan = None
                if person.plan is None:
                    continue
                if rests and person.number >= self.group["cover"]:
                    if not person.busy:
                        person.place = self.group["at"]
                    continue
                self._here.append(person)

    def state(self) -> str:
        """Why somebody has to be waited for."""
        self._look()
        if not self._on:
            return "closed"
        return "break" if self.human and not self._here and all(rests for *_, rests in self._on) else "waits"

    def leaves_at(self, person: Person) -> float:
        """When this one goes: the next break, or the end of the shift."""
        t, plan = self.clock.now - person.midnight, person.plan
        if person.number >= self.group["cover"]:
            for a, b in plan["breaks"]:
                if t < b:
                    return person.midnight + a
        return person.midnight + plan["to"]

    # -- taking and giving back ---------------------------------------------------------------------------------------------------------------------
    def _count(self) -> None:
        self.spent += self.busy * (self.clock.now - self._from)
        self._from = self.clock.now

    def take(self, on: Callable[[], None], many: int, place: list[float], got: list[Any], tell: Callable[[str], None]) -> None:
        self.line.append((on, many, place, got, tell))
        self.look()

    def give(self, got: list[Any]) -> None:
        self._count()
        self.busy -= len(got)
        for person in got:
            if person is not None:
                person.busy, person.since = False, self.clock.now
        self.look()

    def look(self) -> None:
        while self.line:
            self._look()
            on, many, place, got, _ = self.line[0]
            if self.human:
                free = [p for p in self._here if not p.busy]
                if len(free) < many:
                    return
                near = sorted(free, key=lambda p: (way(p.place, place) if self.group["walk"] else 0.0, p.since, p.number))[:many]
                for person in near:
                    person.busy = True
                got[:] = near
            else:
                if self.busy + many > self.group["count"] * len(self._on):
                    return
                got[:] = [None] * many
            self._count()
            self.busy += many
            self.line.popleft()
            self.clock.after(0.0, on)

    def turn(self) -> None:
        """A shift or a break begins or ends."""
        if self.line:
            state = self.state()
            for *_, tell in self.line:
                tell(state)
        self.look()

    def total(self) -> float:
        self._count()
        return self.spent

    # -- what is human about it ---------------------------------------------------------------------------------------------------------------------
    def pace(self, person: Person) -> float:
        """So many times the usual time this one takes now."""
        t, group = self.clock.now, self.group
        hour = t % DAY / 3600
        slow = 1 + group["night"] if hour >= 22 or hour < 6 else 1.0
        return person.pace * slow * (1 + group["tires"] * max(0.0, t - person.midnight - person.plan["from"]) / (8 * 3600))

    def goes_wrong(self, what: str) -> bool:
        """Whether a set-up (``errors``) or a load (``slips``) went wrong."""
        share = self.group[what]
        if not share:
            return False
        hour = self.clock.now % DAY / 3600
        wrong = self.chance.random() < share * (NIGHT if hour >= 22 or hour < 6 else LATE if hour >= 14 else 1.0)
        self.told[what] += wrong
        return wrong

    def differs(self) -> float:
        """One piece of work by hand against the usual one: never below nothing, and with a tail to the long side."""
        if not self.group["varies"]:
            return 1.0
        wide = math.sqrt(math.log(1 + self.group["varies"] ** 2))
        return math.exp(self.chance.gauss(-wide * wide / 2, wide))


class Hands:
    """Those of a crew who are at one place just now. ``be`` hears what the place does meanwhile."""

    def __init__(self, clock: "Clock", crew: Crew | None, place: list[float], be: Callable[[str, str], None]) -> None:
        self.clock, self.crew, self.place, self.be = clock, crew, place, be
        self.got: list[Any] = []

    @property
    def human(self) -> bool:
        return self.crew is not None and self.crew.human

    def come(self, what: str, many: int = 1) -> Iterator[Any]:
        """Waits until so many are here; they stay until leave()."""
        crew = self.crew
        if crew is None or len(self.got) >= many:
            return
        self.leave()                                                    # all come together: who waits here for a second one could wait for ever
        got: list[Any] = []
        self.be(crew.state(), what)
        yield lambda on: crew.take(on, many, self.place, got, lambda state: self.be(state, what))
        self.got = got
        if crew.group["walk"]:
            far = [way(p.place, self.place) for p in got]
            if max(far) > 0:
                self.be("walk", what)
                yield max(far) / crew.group["walk"]
                crew.told["walked"] += sum(far)
                crew.told["walks"] += sum(far) / crew.group["walk"]
            for person in got:
                person.place = self.place

    def leave(self, but: int = 0) -> None:
        if self.crew is not None and len(self.got) > but:
            gone, self.got = self.got[but:], self.got[:but]
            self.crew.give(gone)

    def pace(self) -> float:
        return max(self.crew.pace(p) for p in self.got) if self.human else 1.0

    def time(self) -> float:
        """Seconds until the first of them goes to a break or home; 0 or less when that is now."""
        if not self.human:
            return math.inf
        left = min(self.crew.leaves_at(p) for p in self.got) - self.clock.now
        return max(left, 1e-6) if left > 0 else left                    # never so little that adding it to the clock changes nothing

    def work(self, state: str, what: str, seconds: float, many: int = 1, job: str = "", whole: bool = False) -> Iterator[Any]:
        """Work by hand. It rests in breaks and between shifts, and others may go on with it; ``whole``: it is finished first."""
        yield from self.come(what, many)
        if not self.human:
            self.be(state, what)
            yield seconds
            return
        crew = self.crew
        seconds *= crew.differs()
        if job and crew.group["learns"]:
            seconds *= 1 + crew.group["learns"] * 0.5 ** max(p.done.get(job, 0) for p in self.got)
        left = 1.0
        while True:
            pace, time = self.pace(), self.time()
            needs = left * seconds * pace
            if whole or needs <= time + GRACE:
                self.be(state, what)
                yield needs
                break
            if time > 0:
                self.be(state, what)
                yield time
                left -= time / (seconds * pace)
            self.leave()
            yield from self.come(what, many)
        if job:
            for person in self.got:
                person.done[job] = person.done.get(job, 0) + 1


__all__ = ["Crew", "Duty", "Hands", "Person", "there", "way"]
