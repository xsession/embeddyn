"""The energy of a run: every signal whose unit is a power, integrated over the time. An example of an embeddyn plugin that
uses each thing a plugin can add: a part, a workspace, metrics, a design rule, an AI tool and a command."""
from embeddyn.mechatronics.drc import found

WATTS = {"W": 1.0, "mW": 1e-3, "uW": 1e-6, "µW": 1e-6, "kW": 1e3}


def energy(names, units, rows):
    """[{signal, joules, average_w, peak_w}], the largest first. ``rows``: [time, value of each name]; a value may be missing."""
    out = []
    for k, name in enumerate(names, 1):
        scale = WATTS.get(units.get(name, ""))
        points = [(row[0], row[k] * scale) for row in rows if row[k] is not None and row[k] == row[k]] if scale else []
        if len(points) < 2:
            continue
        joules = sum((b[0] - a[0]) * (a[1] + b[1]) / 2 for a, b in zip(points, points[1:]))
        seconds = points[-1][0] - points[0][0]
        if seconds > 0:
            out.append({"signal": name, "joules": joules, "average_w": joules / seconds, "peak_w": max(p[1] for p in points)})
    return sorted(out, key=lambda r: -abs(r["joules"]))


def setup(plugin):
    plugin.part("parts:PowerMeter", "Power meter", description="Voltage and current in; power, energy and the charge drawn out")

    def lasts(rows):
        """How long the battery of the settings feeds each signal, in hours."""
        battery = plugin.setting("battery_wh")
        return [{**r, "battery_hours": battery / r["average_w"] if r["average_w"] > 0 else None} for r in rows]

    @plugin.on_run("run_finished")
    def metrics(run):
        for row in energy(run.names, run.units, run.rows):
            run.metrics[f"energy.{row['signal']}"] = row["joules"]

    @plugin.get("summary")
    def summary(query):
        run = plugin.run(query.get("run", ""))
        if run is None:
            return {"run": None, "rows": [], "battery_wh": plugin.setting("battery_wh")}
        return {"run": run.id, "status": run.status, "battery_wh": plugin.setting("battery_wh"), "rows": lasts(energy(run.names, run.units, list(run.rows)))}

    @plugin.rule("unit", "Power without a unit", text="A signal called power whose unit is no power is left out of the energy of a run.")
    def unit(context):
        for name, signal in (context.graph.get("signals") or {}).items():
            has = str(signal.get("unit") or "")
            if name.rpartition(".")[2].endswith("power") and has not in WATTS:
                yield found(f"{name} has the unit {has or 'nothing'}: give it W, or its energy is not counted", name)

    def of_kept(run_id=""):
        from embeddyn.mechatronics.gui.runs import RunHistory
        history = RunHistory()
        runs = history.listing()["runs"]
        if not runs:
            raise ValueError("there is no run yet")
        record = history.get(run_id or runs[0]["id"])
        return record, lasts(energy(record["names"], record["units"], history.rows(record["id"]).tolist()))

    @plugin.tool("Energy in joules, average and peak power of every power signal of a run, and how long the battery lasts.",
                 {"run": {"type": "string", "description": "the id of a run, from run_list; empty: the latest"}})
    def of_run(bench, run=""):
        record, rows = of_kept(run)
        return {"run": record["id"], "battery_wh": plugin.setting("battery_wh"), "signals": rows,
                "note": "" if rows else "no signal of this run has a unit of power (W, mW, kW)"}

    @plugin.command("report")
    def report(run: str = ""):
        """The energy of a kept run (--run ID), or of the latest."""
        try:
            record, rows = of_kept(run)
        except (ValueError, LookupError) as error:
            raise SystemExit(f"error: {error}") from None
        print(f"{record.get('title') or record['id']}, {record['started']}")
        for r in rows:
            print(f"{r['signal']:36} {r['joules']:12.4g} J   average {r['average_w']:9.4g} W   peak {r['peak_w']:9.4g} W")
        if not rows:
            print("no signal has a unit of power")
