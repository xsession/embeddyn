"""What a hall says: the plan with its programs worked out, run many times over, and put against the sum that a planner would write down."""
from __future__ import annotations

import copy
import math
import multiprocessing
import os
import statistics
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

from .. import cutheat
from . import life, programs
from .people import Duty
from .plan import DAY, HUMAN, TOOL, PlanError, when, written_out
from .run import STATES, Hall

Said = Callable[[str, float], None]


def prepared(doc: dict[str, Any], root: Path, said: Said | None = None) -> dict[str, Any]:
    """{plan, made: what each program does, works: what the hall needs of it, lines: how long the tools last}."""
    tell, plan = said or (lambda what, share: None), written_out(doc)
    made = {}
    for n, program in enumerate(plan["programs"]):
        share = n / max(1, len(plan["programs"]))
        tell(f"the program {program['name']}", share)
        made[program["name"]] = programs.of(program, root, lambda s, n=n: tell(f"the program {plan['programs'][n]['name']}", (n + s) / len(plan["programs"])))
    known = {t["name"] for t in plan["tools"]}
    for one in made.values():                                        # tools that a program brings along
        for tool in one["tools"]:
            if tool not in known:
                known.add(tool)
                plan["tools"].append({**copy.deepcopy(TOOL), "name": tool})
    return {"plan": plan, "made": made, **worked(plan, made)}


def worked(plan: dict[str, Any], made: dict[str, dict[str, Any]], speed: float = 1.0) -> dict[str, Any]:
    """Seconds and wear of each program with what was measured, and with all cutting speeds and feeds ``speed`` times as high."""
    tools, works, lines = {t["name"]: t for t in plan["tools"]}, {}, {}
    for program in plan["programs"]:
        one, faster = made[program["name"]], speed * program["speed"]
        cuts = one["cuts"] if one["from"] == "milled" else 0.0
        seconds = one["seconds"] - cuts + cuts / faster
        spread, measured = program["spread"], program["measured"]
        fits = 1.0
        if measured:                                                 # at the speed of the program as it is
            fits = statistics.fmean(measured) / (one["seconds"] - cuts + cuts / program["speed"])
            if len(measured) > 2:
                spread = min(1.0, statistics.stdev(measured) / statistics.fmean(measured))
        wear = {}
        for tool, rows in one["tools"].items():
            line = lines.setdefault(f"{tool} in {one['material']}", {"tool": tool, "material": one["material"], **life.fitted(one["material"], [r for r in tools[tool]["measured"] if r["material"] in ("", one["material"])])})
            wear[tool] = sum(spent * fits / faster / 60 / life.minutes(line, v * faster) for v, spent in rows)
        for tool, parts in program["tools"].items():                 # said by hand: how many parts it lasts
            wear[tool] = faster ** (cutheat.TAYLOR - 1) / parts
        works[program["name"]] = {"seconds": seconds * fits, "spread": spread, "joule": one["joule"], "wear": wear, "fits": fits}
    return {"works": works, "lines": lines}


# -- many runs -------------------------------------------------------------------------------------------------------------------------------------
def _some(plan: dict[str, Any], works: dict[str, Any], seeds: list[int]) -> list[dict[str, Any]]:
    return [Hall(plan, works, seed).go() for seed in seeds]


def runs(jobs: list[tuple[dict[str, Any], dict[str, Any]]], repeats: int, said: Callable[[float], None] | None = None) -> list[list[dict[str, Any]]]:
    """Each (plan, works) ``repeats`` times. The same number has the same chances in all of them, so that differences are those of the plans."""
    seeds = [jobs[0][0]["seed"] + n for n in range(repeats)]
    out: list[list[Any]] = [[None] * repeats for _ in jobs]
    first = Hall(*jobs[0], seeds[0]).go()
    out[0][0] = first
    todo = [(j, n) for j in range(len(jobs)) for n in range(repeats) if (j, n) != (0, 0)]
    if first["events"] * len(todo) < 1.5e6 or not todo:
        for done, (j, n) in enumerate(todo):
            out[j][n] = Hall(*jobs[j], seeds[n]).go()
            if said:
                said((done + 1) / len(todo))
        return out
    with ProcessPoolExecutor(max(1, min(4, (os.cpu_count() or 2) // 2)), mp_context=multiprocessing.get_context("spawn")) as pool:
        size = max(1, min(5, repeats // 4))
        parts: dict[Any, tuple[int, list[int]]] = {}
        for j in range(len(jobs)):
            mine = [n for k, n in todo if k == j]
            for a in range(0, len(mine), size):
                parts[pool.submit(_some, *jobs[j], [seeds[n] for n in mine[a:a + size]])] = (j, mine[a:a + size])
        try:
            for done, future in enumerate(as_completed(parts)):
                j, which = parts[future]
                for n, result in zip(which, future.result()):
                    out[j][n] = result
                if said:
                    said((done + 1) / len(parts))
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    return out


def spread(values: list[float]) -> dict[str, float]:
    """The middle, and between which numbers eight of ten runs are."""
    rows = sorted(values)

    def at(share: float) -> float:
        spot = share * (len(rows) - 1)
        low = int(spot)
        return rows[low] + (rows[min(low + 1, len(rows) - 1)] - rows[low]) * (spot - low)
    return {"low": at(0.1), "middle": at(0.5), "high": at(0.9), "mean": statistics.fmean(rows)}


def _served(plan: dict[str, Any], machine: dict[str, Any]) -> Duty | None:
    group = next((g for g in plan["people"] if g["name"] == machine["people"]), None)
    return Duty(plan, group["shifts"]) if group else None


def open_share(plan: dict[str, Any], machine: dict[str, Any]) -> float:
    """The share of the week in which somebody can serve the machine."""
    duty = _served(plan, machine)
    return duty.share() if duty else 1.0


def after(plan: dict[str, Any], machine: dict[str, Any], hours: float) -> float:
    """The day on which so many hours have passed in the shifts of who serves the machine, from Monday 0:00."""
    duty = _served(plan, machine)
    return duty.after(hours) / DAY if duty else hours / 24


def estimate(ready: dict[str, Any]) -> dict[str, Any]:
    """What a planner adds up: hours of each row of machines, with the times as the programs ask for them, with the ramps of the
    machines, and with loading and at least one change-over of each machine for each program."""
    plan, made, works = ready["plan"], ready["made"], ready["works"]
    rows = {m["name"]: {"asked": 0.0, "ramps": 0.0, "serve": 0.0} for m in plan["machines"]}
    machines = {m["name"]: m for m in plan["machines"]}
    for product in plan["products"]:
        lots = math.ceil(product["pieces"] / product["lot"])
        for step in product["route"]:
            machine, row = machines[step["machine"]], rows[step["machine"]]
            loads = sum(math.ceil(n / machine["hold"]) for n in [product["lot"]] * (product["pieces"] // product["lot"]) + ([product["pieces"] % product["lot"]] if product["pieces"] % product["lot"] else []))
            times = loads if machine["together"] else product["pieces"]
            row["asked"] += times * (step["seconds"] or made[step["program"]]["asked"]) / 3600
            row["ramps"] += times * (step["seconds"] or works[step["program"]]["seconds"]) / 3600
            row["serve"] += (loads * (machine["swap"] or step["load"]) + min(lots, machine["count"]) * step["setup"]) / 3600
    for name, row in rows.items():
        machine = machines[name]
        for key in ("asked", "ramps"):
            row[f"{key}_days"] = after(plan, machine, row[key] / machine["count"])
        row["served_days"] = after(plan, machine, (row["ramps"] + row["serve"]) / machine["count"])
    slow = max(rows, key=lambda n: rows[n]["asked_days"])
    return {"rows": rows, "slowest": slow, "days": rows[slow]["asked_days"], "days_ramps": max(r["ramps_days"] for r in rows.values()), "days_served": max(r["served_days"] for r in rows.values())}


def told(ready: dict[str, Any], results: list[dict[str, Any]]) -> dict[str, Any]:
    """The runs in numbers for people."""
    plan, works = ready["plan"], ready["works"]
    ends = spread([r["end"] / DAY for r in results])
    price = {t["name"]: t["price"] for t in plan["tools"]}
    out: dict[str, Any] = {"repeats": len(results), "finished": sum(r["finished"] for r in results) / len(results), "days": ends, "ends": {k: when(ends[k] * DAY) for k in ("low", "middle", "high")}, "products": [], "machines": [], "tools": [], "people": []}
    for product in plan["products"]:
        rows = [r["products"][product["name"]] for r in results]
        last = [r["last"] / DAY for r in rows if not r["open"] and r["last"] is not None]
        out["products"].append({"name": product["name"], "title": product["title"], "pieces": product["pieces"], "good": statistics.fmean(r["good"] for r in rows), "again": statistics.fmean(r["again"] for r in rows), "days": spread(last) if last else None, "ready": len(last) / len(rows),
                                "when": when(spread(last)["high"] * DAY) if last else "", "due": product["due_day"], "in_time": sum(d <= product["due_day"] for d in last) / len(rows) if product["due_day"] else None,
                                "through_h": statistics.fmean(r["through"] for r in rows) / 3600})
    for machine in plan["machines"]:
        names = [f"{machine['name']} {n + 1}" if machine["count"] > 1 else machine["name"] for n in range(machine["count"])]
        states = {k: statistics.fmean(sum(r["spent"][n][k] for n in names) / len(names) / max(r["end"], 1e-9) for r in results) for k in STATES}
        out["machines"].append({"name": machine["name"], "title": machine["title"], "count": machine["count"], "states": states, "works_h": statistics.fmean(sum(r["spent"][n]["works"] for n in names) for r in results) / 3600,
                                "taken": 1 - states["idle"], "line": statistics.fmean(r["line"][machine["name"]] for r in results), "waits_h": statistics.fmean(r["waits"][machine["name"]] for r in results) / 3600,
                                "failed": statistics.fmean(r["failed"][machine["name"]] for r in results), "tools": {t: statistics.fmean(r["used"][machine["name"]].get(t, 0) for r in results) for t in price if any(r["used"][machine["name"]].get(t) for r in results)}})
    needs = {t: 0.0 for t in price}
    for product in plan["products"]:
        for step in product["route"]:
            for tool, w in (works[step["program"]]["wear"] if step["program"] else {}).items():
                needs[tool] += w * product["pieces"]
    for tool in plan["tools"]:
        name = tool["name"]
        used = spread([r["tools"][name] for r in results])
        out["tools"].append({"name": name, "used": used, "worn": needs[name], "broke": statistics.fmean(r["broke"][name] for r in results), "cost": used["mean"] * tool["price"], "waits_h": statistics.fmean(r["dry"][name] for r in results) / 3600})
    for group in plan["people"]:
        duty = Duty(plan, group["shifts"])
        hours = [duty.hours(r["end"]) for r in results]
        human = [r["human"][group["name"]] for r in results if group["name"] in r["human"]]
        out["people"].append({"name": group["name"], "count": group["count"], "busy": statistics.fmean(r["people"][group["name"]] / 3600 / max(h * group["count"], 1e-9) for r, h in zip(results, hours)),
                              "hours": statistics.fmean(hours) * group["count"], "cost": statistics.fmean(hours) * group["count"] * group["pay"],
                              "human": {"km": statistics.fmean(h["walked"] for h in human) / 1000, "walks_h": statistics.fmean(h["walks"] for h in human) / 3600, "absent": sum(h["absent"] for h in human) / max(1, sum(h["turns"] for h in human)),
                                        "errors": statistics.fmean(h["errors"] for h in human), "slips": statistics.fmean(h["slips"] for h in human)} if human else None})
    out["kwh"] = statistics.fmean(r["kwh"] for r in results)
    out["scrap"] = statistics.fmean(r["scrap"] for r in results)
    out["cost"] = {"tools": sum(t["cost"] for t in out["tools"]), "energy": out["kwh"] * plan["kwh_price"], "people": sum(p["cost"] for p in out["people"])}
    if plan["carts"]["count"]:
        out["carts"] = statistics.fmean(r["carts"] / max(r["end"], 1e-9) for r in results) / plan["carts"]["count"]
    if plan["cranes"]["count"]:
        out["cranes"] = statistics.fmean(r["cranes"] / max(r["end"], 1e-9) for r in results) / plan["cranes"]["count"]
    out["holds_up"] = _holds_up(plan, out)
    return out


def _holds_up(plan: dict[str, Any], out: dict[str, Any]) -> list[str]:
    """What keeps the hall from being faster, in sentences, the greatest first."""
    said = []
    open_ = {m["name"]: open_share(plan, m) for m in plan["machines"]}
    worst = max(out["machines"], key=lambda m: (m["taken"] - m["states"]["closed"] - m["states"]["break"]) / max(open_[m["name"]], 1e-9) if open_[m["name"]] < 1 else m["taken"])
    said.append((worst["taken"], f"{worst['title']} is the narrowest place: it has work {worst['taken'] * 100:.0f} % of the time, with {worst['line']:.1f} lots before it on average."))
    for m in out["machines"]:
        s = m["states"]
        for key, least, words in (("waits", 0.08, "waits for a person although the shift is there"), ("closed", 0.15, "stands ready while nobody is on shift"), ("break", 0.03, "stands still in the breaks"), ("walk", 0.03, "waits for somebody who is on the way to it"), ("crane", 0.03, "waits for a crane"), ("blocked", 0.05, "cannot give its lots away: the next place is full"),
                                  ("broken", 0.05, "is broken"), ("tool", 0.05, "gets new tools"), ("setup", 0.10, "is changed over")):
            if s[key] >= least:
                said.append((s[key] * 0.9, f"{m['title']} {words}, {s[key] * 100:.0f} % of the time."))
    for t in out["tools"]:
        if t["waits_h"] > 0.5:
            said.append((0.5, f"Machines wait {t['waits_h']:.0f} h for new tools {t['name']}: order them earlier, or more at once."))
    if out.get("carts", 0) > 0.8:
        said.append((out["carts"] * 0.9, f"The carts are on their way {out['carts'] * 100:.0f} % of the time."))
    if out.get("cranes", 0) > 0.5:
        said.append((out["cranes"] * 0.9, f"The cranes are busy {out['cranes'] * 100:.0f} % of the time."))
    for p in out["people"]:
        if p["human"] and p["human"]["errors"] + p["human"]["slips"] >= 1:
            said.append((0.04, f"{p['name']}: {p['human']['errors']:.0f} set-ups are done twice and {p['human']['slips']:.0f} loads are lost by mistake in a run."))
    if out["finished"] < 1:
        stuck = [m["title"] for m in out["machines"] if m["states"]["blocked"] > 0.05]
        said.append((9, f"Not all is ready after {plan['days']:g} days in {(1 - out['finished']) * 100:.0f} % of the runs." + (f" {', '.join(stuck)} cannot give lots away: machines that wait for each other's places never get on." if stuck else "")))
    return [w for _, w in sorted(said, key=lambda r: -r[0])[:8]]


def changes(ready: dict[str, Any], out: dict[str, Any]) -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """Plans with one thing changed: (what, plan, works)."""
    plan, made, works = ready["plan"], ready["made"], ready["works"]
    rows: list[tuple[str, dict[str, Any], dict[str, Any]]] = []

    def one(what: str, change: Callable[[dict[str, Any]], None]) -> None:
        other = copy.deepcopy(plan)
        change(other)
        rows.append((what, other, works))
    for m in sorted(out["machines"], key=lambda m: -m["taken"])[:2]:
        one(f"one more {m['title']}", lambda p, n=m["name"]: next(x for x in p["machines"] if x["name"] == n).__setitem__("count", next(x for x in p["machines"] if x["name"] == n)["count"] + 1))
    for g in sorted(out["people"], key=lambda g: -g["busy"])[:2]:
        one(f"one more in {g['name']}", lambda p, n=g["name"]: next(x for x in p["people"] if x["name"] == n).__setitem__("count", g["count"] + 1))
    if plan["carts"]["count"]:
        one("one more cart", lambda p: p["carts"].__setitem__("count", p["carts"]["count"] + 1))
    if plan["cranes"]["count"]:
        one("one more crane", lambda p: p["cranes"].__setitem__("count", p["cranes"]["count"] + 1))
    rests = [g["name"] for g in plan["people"] if g["count"] > 1 and g["cover"] < g["count"] // 2 and any(plan["shifts"][s]["breaks"] for s in g["shifts"])]
    if rests:
        one("half of the people stay in the breaks", lambda p: [g.__setitem__("cover", g["count"] // 2) for g in p["people"] if g["name"] in rests])
    if any(g[k] for g in plan["people"] for k in HUMAN) or rests:
        def clockwork(p: dict[str, Any]) -> None:
            for g in p["people"]:
                g.update(dict.fromkeys(HUMAN, 0.0))
            for shift in p["shifts"].values():
                shift["breaks"] = []
        one("people like clockwork: what the human factor costs", clockwork)
    if any(w["wear"] for w in works.values()):
        for speed in (0.8, 0.9, 1.1, 1.25):
            rows.append((f"cutting speeds and feeds {'+' if speed > 1 else '−'}{abs(speed - 1) * 100:.0f} %", plan, worked(plan, made, speed)["works"]))
        for at in (0.6, 1.0):
            one(f"tools changed at {at * 100:.0f} % of their life", lambda p, at=at: [t.__setitem__("change_at", at) for t in p["tools"]])
    if any(m["fails_every_h"] for m in plan["machines"]):
        one("no machine fails", lambda p: [m.__setitem__("fails_every_h", 0.0) for m in p["machines"]])
    return rows


def study(doc: dict[str, Any], root: Path, said: Said | None = None, compare: bool = True) -> dict[str, Any]:
    """Everything: {plan, programs, lines, estimate, runs, changes, trace, moves}."""
    tell = said or (lambda what, share: None)
    ready = prepared(doc, root, said)
    plan, works = ready["plan"], ready["works"]
    tell("the hall", 0.0)
    results = runs([(plan, works)], plan["repeats"], lambda s: tell("the hall", s))[0]
    out = told(ready, results)
    shown = Hall(plan, works, plan["seed"], trace=True)
    shown.go()
    answer = {"plan": plan, "estimate": estimate(ready), "runs": out, "lines": ready["lines"], "trace": shown.trace, "moves": shown.moves, "changes": [],
              "programs": [{"name": p["name"], **{k: v for k, v in ready["made"][p["name"]].items() if k != "tools"}, "used": works[p["name"]]["seconds"], "fits": works[p["name"]]["fits"], "spread": works[p["name"]]["spread"], "wear": works[p["name"]]["wear"]} for p in plan["programs"]]}
    if compare:
        others, few = changes(ready, out), min(plan["repeats"], 10)
        if others:
            tell("what a change would do", 0.0)
            found = runs([(plan, works), *((p, w) for _, p, w in others)], few, lambda s: tell("what a change would do", s))
            base = _short(plan, found[0])
            answer["changes"] = [{"what": "as it is", **base}, *({"what": what, **_short(p, r), **_against(found[0], r)} for (what, p, _), r in zip(others, found[1:]))]
    return answer


def _against(base: list[dict[str, Any]], other: list[dict[str, Any]]) -> dict[str, Any]:
    """How many days sooner a change is, run by run against the same chances, and whether that is more than chance: three times its standard error, as one of many changes is always lucky."""
    days = [(a["end"] - b["end"]) / DAY for a, b in zip(base, other)]
    sooner = statistics.fmean(days)
    error = statistics.stdev(days) / math.sqrt(len(days)) if len(days) > 1 else 0.0
    return {"sooner": sooner, "error": error, "sure": len(days) > 2 and abs(sooner) > max(3 * error, 0.02)}


def _short(plan: dict[str, Any], results: list[dict[str, Any]]) -> dict[str, float]:
    price = {t["name"]: t["price"] for t in plan["tools"]}
    return {"days": spread([r["end"] / DAY for r in results])["middle"], "finished": sum(r["finished"] for r in results) / len(results), "tools": statistics.fmean(sum(r["tools"].values()) for r in results),
            "cost": statistics.fmean(sum(n * price[t] for t, n in r["tools"].items()) for r in results), "broke": statistics.fmean(sum(r["broke"].values()) for r in results), "scrap": statistics.fmean(r["scrap"] for r in results)}


def lines(answer: dict[str, Any]) -> list[str]:
    """An estimate as text."""
    r, e = answer["runs"], answer["estimate"]
    d = r["days"]
    out = [f"{answer['plan']['name']}: ready after {d['middle']:.1f} days ({r['ends']['middle']}); eight of ten runs: {d['low']:.1f} to {d['high']:.1f}, {r['repeats']} runs" + ("" if r["finished"] == 1 else f"; only {r['finished'] * 100:.0f} % of the runs get ready"),
           f"  the programs as written, slowest machines alone ({e['slowest']}): {e['days']:.1f} days; with ramps and measured times {e['days_ramps']:.1f}; with loading {e['days_served']:.1f}", "", "orders"]
    out += [f"  {p['title']:<24.24} {p['good']:>8.0f} good of {p['pieces']:<8} " + (f"{p['days']['middle']:6.1f} days" if p["days"] else "   not ready") + (f", in time in {p['in_time'] * 100:.0f} % of the runs" if p["in_time"] is not None else "") for p in r["products"]]
    out += ["", f"machines {'':<16}  works  served  broken  no shift  no work   lots waiting"]
    out += [f"  {m['title'] + ' x' + str(m['count']):<24.24}" + "".join(f"{100 * v:>{w}.0f} %" for v, w in ((m["states"]["works"], 5), (sum(m["states"][k] for k in ("setup", "load", "tool", "walk", "crane")), 6), (m["states"]["broken"], 6), (m["states"]["closed"] + m["states"]["break"], 8), (m["states"]["idle"], 7))) + f"{m['line']:>12.1f}" for m in r["machines"]]
    if r["tools"]:
        out += ["", f"tools {'':<19}   used   worn by cutting   broken       cost"]
        out += [f"  {t['name']:<24.24}{t['used']['mean']:>6.0f} {t['worn']:>17.1f} {t['broke']:>8.1f} {t['cost']:>10.0f}" for t in r["tools"]]
    if human := [p for p in r["people"] if p["human"]]:
        out += ["", f"people {'':<18}  at work   walked   absent   set-ups twice   loads lost"]
        out += [f"  {p['name'] + ' x' + str(p['count']):<24.24}{100 * p['busy']:>6.0f} %{p['human']['km']:>6.0f} km{100 * p['human']['absent']:>7.0f} %{p['human']['errors']:>16.1f}{p['human']['slips']:>13.1f}" for p in human]
    guessed = [f"{v['tool']} in {v['material']}" for v in answer["lines"].values() if v["from"] == "book"]
    out += ["", *(f"- {w}" for w in r["holds_up"])]
    if guessed:
        out += [f"- The life of {', '.join(guessed)} is from a table: give measured tools to make it yours."]
    if answer["changes"]:
        out += ["", f"what if {'':<44}   days    sooner    tools   tool cost"]
        out += [f"  {c['what']:<50.50}" + (f"{c['days']:>7.1f}" if c["finished"] == 1 else "  never") + (f"{c['sooner']:>10.1f}" if c.get("sure") else f"{'':>10}" if "sure" not in c else f"{'chance':>10}") + f"{c['tools']:>9.0f} {c['cost']:>11.0f}" for c in answer["changes"]]
    return out


__all__ = ["PlanError", "changes", "estimate", "lines", "prepared", "runs", "study", "told", "worked"]
