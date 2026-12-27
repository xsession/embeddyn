"""The hall in time, event by event. Every machine, lot and cart is a small process; people and carts are pools that they wait for.

What chance decides: how long manned work takes (``spread`` of a program), when a machine fails (exponential in its working hours) and how long the repair takes
(exponential), how long a single tool lasts (Weibull round Taylor's line), and which parts are scrap. Two runs with one seed are the same."""
from __future__ import annotations

import heapq
import math
import random
from collections import deque
from typing import Any, Callable, Iterator

from .life import shape_of
from .plan import DAY, WEEK, DAYS, places

STATES = ("works", "setup", "load", "tool", "waits", "closed", "blocked", "broken", "idle")
SAID = {"works": "works", "setup": "is changed over", "load": "is loaded", "tool": "gets a tool", "waits": "waits for a person", "closed": "waits for the next shift", "blocked": "cannot give its lot away", "broken": "is broken", "idle": "has no work"}


class Clock:
    """The processes: generators that yield seconds to sleep, or a Pool or Shelf that wakes them."""

    def __init__(self) -> None:
        self.now, self._heap, self._n, self.events = 0.0, [], 0, 0

    def after(self, seconds: float, what: Callable[[], None]) -> None:
        self._n += 1
        heapq.heappush(self._heap, (self.now + max(0.0, seconds), self._n, what))

    def go(self, process: Iterator[Any]) -> None:
        def on() -> None:
            try:
                wants = next(process)
            except StopIteration:
                return
            if isinstance(wants, (int, float)):
                self.after(wants, on)
            else:
                wants(on)                                         # something to wait for: it calls ``on`` when it is there
        self.after(0.0, on)

    def until(self, end: float, enough: Callable[[], bool]) -> None:
        while self._heap and self._heap[0][0] <= end and not enough():
            self.now, _, what = heapq.heappop(self._heap)
            self.events += 1
            what()


class Pool:
    """People of a group, or carts: ``size(t)`` of them are there; who is at work when a shift ends finishes that piece of work."""

    def __init__(self, clock: Clock, size: Callable[[float], int]) -> None:
        self.clock, self.size, self.busy, self.line, self.spent, self._from = clock, size, 0, deque(), 0.0, 0.0

    def _count(self) -> None:
        self.spent += self.busy * (self.clock.now - self._from)
        self._from = self.clock.now

    def take(self, on: Callable[[], None]) -> None:
        self.line.append(on)
        self.look()

    def give(self) -> None:
        self._count()
        self.busy -= 1
        self.look()

    def look(self) -> None:
        while self.line and self.busy < self.size(self.clock.now):
            self._count()
            self.busy += 1
            self.clock.after(0.0, self.line.popleft())

    def total(self) -> float:
        self._count()
        return self.spent


class Shelf:
    """New tools of one kind. ``stock`` 0: there are always enough. When half are gone, as many as were there are ordered."""

    def __init__(self, clock: Clock, tool: dict[str, Any]) -> None:
        self.clock, self.tool, self.left, self.coming, self.line, self.taken, self.dry = clock, tool, tool["stock"], False, deque(), 0, 0.0

    def take(self, on: Callable[[], None]) -> None:
        self.line.append((on, self.clock.now))
        self._look()

    def _look(self) -> None:
        while self.line and (self.left > 0 or not self.tool["stock"]):
            on, since = self.line.popleft()
            self.left -= 1
            self.taken += 1
            self.dry += self.clock.now - since
            self.clock.after(0.0, on)
        if self.tool["stock"] and self.left <= self.tool["stock"] / 2 and not self.coming:
            self.coming = True

            def come() -> None:
                self.left += self.tool["stock"]
                self.coming = False
                self._look()
            self.clock.after(self.tool["lead_days"] * DAY, come)


class Lot:
    __slots__ = ("product", "number", "pieces", "step", "spot", "since", "due")

    def __init__(self, product: dict[str, Any], number: int, pieces: int) -> None:
        self.product, self.number, self.pieces, self.step, self.spot, self.since = product, number, pieces, 0, None, 0.0
        self.due = product["due_day"] * DAY or math.inf


class Row:
    """Machines of one kind, and the lots that wait before them."""

    def __init__(self, machine: dict[str, Any]) -> None:
        self.machine, self.line, self.free, self.coming, self.blocked = machine, [], deque(), 0, deque()


def shift_ends(plan: dict[str, Any]) -> list[float]:
    """The moments of a week at which some shift begins or ends."""
    out = {0.0}
    for shift in plan["shifts"].values():
        for day in shift["days"]:
            for t in (shift["from"], shift["to"]):
                out.add((DAYS.index(day) * DAY + t) % WEEK)
    return sorted(out)


def there(plan: dict[str, Any], names: list[str]) -> Callable[[float], int]:
    """How many of the named shifts are at work at ``t``."""
    spans = []
    for name in names:
        shift = plan["shifts"][name]
        for day in shift["days"]:
            begins = DAYS.index(day) * DAY
            for week in (-WEEK, 0.0):
                spans.append((begins + shift["from"] + week, begins + shift["to"] + week))
                spans.append((begins + shift["from"] + week + WEEK, begins + shift["to"] + week + WEEK))
    spans = sorted(set(spans))

    def at(t: float) -> int:
        t %= WEEK
        return sum(a <= t < b for a, b in spans)
    return at


class Hall:
    def __init__(self, plan: dict[str, Any], works: dict[str, dict[str, Any]], seed: int, trace: bool = False) -> None:
        """``works``: for each program {seconds, spread, joule, wear: {tool: share of a tool's life that one load takes}}."""
        self.plan, self.works, self.chance, self.clock = plan, works, random.Random(seed), Clock()
        self.trace: list[list[Any]] | None = [] if trace else None
        self.moves: list[list[Any]] = []
        self.people: dict[str, Pool] = {}
        for group in plan["people"]:
            on = there(plan, group["shifts"])
            self.people[group["name"]] = Pool(self.clock, lambda t, on=on, n=group["count"]: n * on(t))
        self.carts = Pool(self.clock, lambda t: plan["carts"]["count"]) if plan["carts"]["count"] else None
        self.tools = {t["name"]: t for t in plan["tools"]}
        self.shelves = {t["name"]: Shelf(self.clock, t) for t in plan["tools"]}
        self.rows = {m["name"]: Row(m) for m in plan["machines"]}
        self.spent: dict[str, dict[str, float]] = {}
        self._end: list[Callable[[], None]] = []
        self.used: dict[str, dict[str, float]] = {}                # by machine: {tool: how many}
        self.broke = {t: 0 for t in self.tools}
        self.failed = {m["name"]: 0 for m in plan["machines"]}
        self.joule = self.scrap = 0.0
        self.waits = {m["name"]: [0.0, 0] for m in plan["machines"]}   # lots before it: seconds, how many
        self.done: dict[str, dict[str, Any]] = {p["name"]: {"good": 0, "last": None, "lots": 0, "through": 0.0} for p in plan["products"]}
        self.open = sum(math.ceil(p["pieces"] / p["lot"]) for p in plan["products"])
        for moment in shift_ends(plan):
            self._shift(moment)
        for machine in plan["machines"]:
            for n, place in enumerate(places(machine)):
                self.clock.go(self._machine(self.rows[machine["name"]], f"{machine['name']} {n + 1}" if machine["count"] > 1 else machine["name"], place))
        for product in plan["products"]:
            left, number = product["pieces"], 0
            while left > 0:
                number += 1
                lot = Lot(product, number, min(left, product["lot"]))
                left -= lot.pieces
                self.clock.after(product["start_day"] * DAY, lambda lot=lot: self._come(lot))

    # -- shifts, lots, carts ------------------------------------------------------------------------------------------------------------
    def _shift(self, moment: float) -> None:
        def turn() -> None:
            for pool in self.people.values():
                pool.look()
            self.clock.after(WEEK, turn)
        self.clock.after(moment, turn)

    def _come(self, lot: Lot) -> None:
        lot.since = lot.since or self.clock.now
        row = self.rows[lot.product["route"][lot.step]["machine"]]
        row.line.append((lot, self.clock.now))
        self._feed(row)

    def _feed(self, row: Row) -> None:
        if row.free and row.line:
            self.clock.after(0.0, row.free.popleft())

    def _pick(self, row: Row, last: str) -> Lot:
        rule, line = self.plan["rule"], row.line

        def rank(entry: tuple[Lot, float]) -> tuple:
            lot, _ = entry
            step = lot.product["route"][lot.step]
            if rule == "due":
                return (lot.due,)
            if rule == "short":
                return (lot.pieces * (step["seconds"] or self.works[step["program"]]["seconds"]),)
            if rule == "same":
                return (self._task(lot) != last,)
            return (0,)
        best = min(range(len(line)), key=lambda n: (rank(line[n]), line[n][1], n))
        lot, came = line.pop(best)
        waits = self.waits[row.machine["name"]]
        waits[0] += self.clock.now - came
        waits[1] += 1
        if row.blocked:                                              # there is a place again
            self.clock.after(0.0, row.blocked.popleft())
        return lot

    @staticmethod
    def _task(lot: Lot) -> str:
        step = lot.product["route"][lot.step]
        return step["program"] or f"{lot.product['name']} {lot.step}"

    def _full(self, row: Row) -> bool:
        room = row.machine["room"]
        return bool(room) and len(row.line) + row.coming >= room

    def _carry(self, lot: Lot, begin: list[float], row: Row) -> Iterator[Any]:
        end, carts = places(row.machine)[0], self.plan["carts"]
        way = abs(end[0] - begin[0]) + abs(end[1] - begin[1])
        if self.carts:
            yield self.carts.take
            t = self.clock.now
            yield way / carts["speed"] + 2 * carts["handling"]
            self.clock.after(way / carts["speed"], self.carts.give)            # it comes back empty
        else:
            t = self.clock.now
        if self.trace is not None and len(self.moves) < 20000:
            self.moves.append([round(t, 1), round(self.clock.now, 1), lot.product["name"], lot.number, begin, end])
        row.coming -= 1
        self._come(lot)

    # -- a machine ---------------------------------------------------------------------------------------------------------------------------
    def _machine(self, row: Row, name: str, place: list[float]) -> Iterator[Any]:
        machine, clock, chance = row.machine, self.clock, self.chance
        spent = self.spent[name] = dict.fromkeys(STATES, 0.0)
        used = self.used.setdefault(machine["name"], {})
        magazine: dict[str, list[float]] = {}                         # tool: how much of its usual life is gone, how much it bears, sister tools left
        crew = self.people.get(machine["people"])
        now = ["idle", 0.0, ""]
        last, holds = "", False
        lasts = chance.expovariate(1 / (machine["fails_every_h"] * 3600)) if machine["fails_every_h"] else math.inf

        def be(state: str, what: str = "") -> None:
            if clock.now > now[1]:
                spent[now[0]] += clock.now - now[1]
                if self.trace is not None and now[0] != "idle":
                    self.trace.append([name, round(now[1], 1), round(clock.now, 1), now[0], now[2]])
            now[:] = [state, clock.now, what]
        self._end.append(lambda: be("idle"))

        def person(what: str) -> Iterator[Any]:
            """Waits until somebody is here; that one stays until leaves()."""
            nonlocal holds
            if crew and not holds:
                be("waits" if crew.size(clock.now) else "closed", what)
                yield crew.take
                holds = True

        def leaves() -> None:
            nonlocal holds
            if holds:
                holds = False
                crew.give()

        def new_tool(tool: str, what: str) -> Iterator[Any]:
            own, kept = self.tools[tool], magazine.get(tool)
            sister = kept is not None and kept[2] >= 1
            if not sister:                                             # somebody brings new ones: this one and its sisters
                yield from person(what)
                be("tool", what)
                for _ in range(1 + own["sisters"]):
                    yield self.shelves[tool].take
                    used[tool] = used.get(tool, 0) + 1
                yield own["change"] * (1 + own["sisters"])
            k = shape_of(own["off"])
            magazine[tool] = [0.0, chance.weibullvariate(1 / math.gamma(1 + 1 / k), k), (kept[2] - 1) if sister else own["sisters"]]

        while True:
            if not row.line:
                be("idle")
                yield row.free.append
                if not row.line:
                    continue
            lot = self._pick(row, last)
            step, task, what = lot.product["route"][lot.step], self._task(lot), f"{lot.product['name']} {lot.number}"
            work = self.works.get(step["program"]) or {"seconds": step["seconds"], "spread": 0.0, "joule": 0.0, "wear": {}}
            if task != last and step["setup"]:
                yield from person(what)
                be("setup", what)
                yield step["setup"]
            last = task
            left, good = lot.pieces, 0
            while left > 0:
                now_in = min(left, machine["hold"])
                left -= now_in
                if step["load"] or machine["attended"]:
                    yield from person(what)
                    if step["load"]:
                        be("load", what)
                        yield step["load"]
                if not machine["attended"]:
                    leaves()
                # one load: a program that wears a tool out more than once is worked in as many parts
                lost, wear = False, work["wear"]
                parts = max([1, *(math.ceil(w * now_in / self.tools[t]["change_at"] - 1e-9) for t, w in wear.items())])
                whole = (step["seconds"] or work["seconds"]) * (1 if machine["together"] else now_in)
                if work["spread"]:
                    whole *= max(0.2, chance.gauss(1, work["spread"]))
                for _ in range(parts):
                    for tool, w in wear.items():
                        bite = w * now_in / parts
                        kept = magazine.get(tool)
                        if kept is None or kept[0] + bite > self.tools[tool]["change_at"] + 1e-9:
                            yield from new_tool(tool, what)
                            if not machine["attended"]:
                                leaves()
                    todo, breaks = whole / parts, []
                    for tool, w in wear.items():
                        kept, bite = magazine[tool], w * now_in / parts
                        if kept[0] + bite >= kept[1]:
                            breaks.append(((kept[1] - kept[0]) / bite * todo, tool))
                        kept[0] += bite
                    end = todo
                    if breaks:
                        end, tool = min(breaks)
                    done = 0.0
                    while done < end - 1e-9:
                        be("works", what)
                        run = min(end - done, lasts)
                        yield run
                        done += run
                        lasts -= run
                        if lasts <= 1e-9:
                            self.failed[machine["name"]] += 1
                            be("broken", what)
                            yield chance.expovariate(1 / (machine["repair_h"] * 3600))
                            lasts = chance.expovariate(1 / (machine["fails_every_h"] * 3600))
                    if breaks:
                        self.broke[tool] += 1
                        yield from new_tool(tool, what)
                        if not machine["attended"]:
                            leaves()
                        if chance.random() < self.tools[tool]["breaks_part"]:
                            lost = True
                            break
                        be("works", what)
                        yield todo - end
                self.joule += work["joule"] * now_in
                if lost:
                    self.scrap += now_in
                elif step["scrap"]:
                    bad = sum(chance.random() < step["scrap"] for _ in range(now_in))
                    self.scrap += bad
                    good += now_in - bad
                else:
                    good += now_in
            leaves()
            # -- away with it ----------------------------------------------------------------------------------------------------------------------------
            lot.pieces = good
            lot.step += 1
            if good and lot.step < len(lot.product["route"]):
                ahead = self.rows[lot.product["route"][lot.step]["machine"]]
                while self._full(ahead):
                    be("blocked", what)
                    yield ahead.blocked.append
                ahead.coming += 1
                clock.go(self._carry(lot, place, ahead))
                continue
            told = self.done[lot.product["name"]]
            told["good"] += good
            told["lots"] += 1
            told["last"] = clock.now
            told["through"] += clock.now - lot.since
            self.open -= 1

    def go(self) -> dict[str, Any]:
        plan, clock = self.plan, self.clock
        clock.until(plan["days"] * DAY, lambda: self.open <= 0)
        end = clock.now if self.open <= 0 else plan["days"] * DAY
        clock.now = end
        for finish in self._end:
            finish()
        pieces = {p["name"]: p["pieces"] for p in plan["products"]}
        kwh = self.joule / 3.6e6
        for machine in plan["machines"]:
            for n in range(machine["count"]):
                own = self.spent[f"{machine['name']} {n + 1}" if machine["count"] > 1 else machine["name"]]
                on = sum(v for k, v in own.items() if k not in ("idle", "closed"))
                kwh += (machine["kw_ready"] * on + machine["kw_works"] * own["works"]) / 3600
        tools = {t: s.taken for t, s in self.shelves.items()}
        return {"finished": self.open <= 0, "end": end, "events": clock.events, "spent": self.spent, "used": self.used, "tools": tools, "broke": self.broke, "dry": {t: s.dry for t, s in self.shelves.items()},
                "failed": self.failed, "scrap": self.scrap, "kwh": kwh, "people": {n: p.total() for n, p in self.people.items()}, "carts": self.carts.total() if self.carts else 0.0,
                "waits": {n: w[0] / max(1, w[1]) for n, w in self.waits.items()}, "line": {n: w[0] / max(end, 1e-9) for n, w in self.waits.items()},
                "products": {n: {**d, "pieces": pieces[n], "through": d["through"] / max(1, d["lots"])} for n, d in self.done.items()}}
