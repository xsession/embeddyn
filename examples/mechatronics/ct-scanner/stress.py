#!/usr/bin/env python3
"""Run the dummy CT scanner at growing sizes and measure what the emulation costs.

For every level the files are generated in a work folder, then everything runs at the same time: the CAN side
(`embeddyn mechatronics run`) and each detector ring (`embeddyn.mechatronics.uartnet run`, one Renode each).
Measured per process: wall time, CPU time and peak memory of the whole process tree; checked: every CAN node
operational and none lost, every detector module heard, no missing answers and no bad frames.

    python stress.py                       # the built-in levels, results to stress-results.md / .json
    python stress.py --levels 1,2          # some of them
    python stress.py --custom 124,124,8,1  # one level: sensors per segment, modules per ring, rings, servers

Renode and the board's platform files must be set up as for the UART network guide (docs/guides/uart-network.md).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import generate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LEVELS = {  # sensors per segment, modules per ring, rings, servers per ring
    1: (6, 16, 1, 1),
    2: (20, 32, 2, 1),
    3: (60, 62, 4, 1),
    4: (124, 124, 4, 1),
    5: (124, 124, 8, 1),
}


def launch(command: list[str], log: Path) -> dict:
    handle = log.open("w", encoding="utf-8")
    process = subprocess.Popen(command, cwd=ROOT, stdout=handle, stderr=subprocess.STDOUT, start_new_session=True)
    return {"process": process, "log": log, "handle": handle, "started": time.monotonic()}


def reap_all(jobs: dict[str, dict], deadline: float) -> dict[str, dict]:
    """Wait for every process; per process: wall time, CPU time and peak memory of its tree."""
    measured: dict[str, dict] = {}
    while len(measured) < len(jobs):
        for name, job in jobs.items():
            if name in measured:
                continue
            pid = job["process"].pid
            done, status, usage = os.wait4(pid, os.WNOHANG)
            if not done and time.monotonic() > deadline:
                try:
                    os.killpg(pid, 15)
                except ProcessLookupError:
                    pass
                done, status, usage = os.wait4(pid, 0)
                job["timed_out"] = True
            if done:
                job["handle"].close()
                measured[name] = {"wall_s": round(time.monotonic() - job["started"], 2),
                                  "cpu_s": round(usage.ru_utime + usage.ru_stime, 2),
                                  "peak_rss_mb": round(usage.ru_maxrss / 1024, 1), "exit": os.waitstatus_to_exitcode(status),
                                  "timed_out": bool(job.get("timed_out"))}
        time.sleep(0.1)
    return measured


def run_level(level: str, sensors: int, modules: int, rings: int, servers: int, can_seconds: float, ring_seconds: float,
              timeout: float, work: Path) -> dict:
    folder = work / f"level-{level}"
    size = generate.write(folder, len(generate.AXES), sensors, modules, rings, servers, can_seconds, 5.0e-4)
    python = sys.executable
    jobs = {"can": launch([python, "-m", "embeddyn", "mechatronics", "run", str(folder / "ct-scanner.yaml"),
                           "--output-root", str(folder / "runs")], folder / "can.log")}
    for index in range(1, rings + 1):
        jobs[f"ring{index}"] = launch([python, "-m", "embeddyn.mechatronics.uartnet", "run", str(folder / f"detector-ring-{index}.yaml"),
                                       "--seconds", str(ring_seconds), "--log", str(folder / f"ring{index}.jsonl")], folder / f"ring{index}.log")
    started = time.monotonic()
    deadline = started + timeout
    measured = reap_all(jobs, deadline)
    wall = time.monotonic() - started

    result = {"level": level, "sensors_per_segment": sensors, "modules_per_ring": modules, "rings": rings, "servers": servers,
              "can_nodes": size["can_nodes"], "mcus": size["mcus"], "can_virtual_s": can_seconds, "ring_virtual_s": ring_seconds,
              "wall_s": round(wall, 1), "cpu_s": round(sum(m["cpu_s"] for m in measured.values()), 1),
              "peak_rss_mb": round(sum(m["peak_rss_mb"] for m in measured.values())), "processes": measured, "problems": []}
    # the CAN side: every node operational, none lost
    can = measured["can"]
    text = (folder / "can.log").read_text(encoding="utf-8", errors="replace")
    result["can_slowdown"] = round(can["wall_s"] / can_seconds, 1)
    if can["exit"] != 0 or can["timed_out"]:
        result["problems"].append(f"CAN side: {'timed out' if can['timed_out'] else 'exit ' + str(can['exit'])}")
    else:
        operational = [float(v) for v in re.findall(r'"\w+\.nodes_operational": ([\d.]+)', text)]
        lost = [float(v) for v in re.findall(r'"\w+\.nodes_lost": ([\d.]+)', text)]
        frames = [float(v) for v in re.findall(r'"\w+(?:_can|\.can)\.frames": ([\d.]+)', text)]
        result["can_frames"] = int(sum(frames))
        if len(operational) != len(generate.AXES) or any(value != sensors + 1 for value in operational):
            result["problems"].append(f"CAN side: operational nodes per segment {operational}, expected {sensors + 1}")
        if any(lost):
            result["problems"].append(f"CAN side: nodes lost {lost}")
    # the rings: every module heard, nothing missing, nothing bad
    frames_total, slowest = 0, 0.0
    for index in range(1, rings + 1):
        ring = measured[f"ring{index}"]
        slowest = max(slowest, ring["wall_s"])
        lines = [line for line in (folder / f"ring{index}.log").read_text(encoding="utf-8", errors="replace").splitlines() if line.startswith("t=")]
        last = lines[-1] if lines else ""
        found = re.search(r"t=\s*([\d.]+) s\s+frames (\d+)\s+nodes heard (\d+)/(\d+)\s+bad (\d+)", last)
        if ring["timed_out"] or ring["exit"] != 0 or not found:
            result["problems"].append(f"ring {index}: {'timed out' if ring['timed_out'] else 'exit ' + str(ring['exit'])}"
                                      + (f" at t={found.group(1)} s" if found else ""))
        if found:
            frames_total += int(found.group(2))
            if found.group(3) != found.group(4):
                result["problems"].append(f"ring {index}: heard {found.group(3)} of {found.group(4)} modules")
            if int(found.group(5)):
                result["problems"].append(f"ring {index}: {found.group(5)} bad frames")
            missing = re.search(r"missing (\d+)", last)
            if missing and int(missing.group(1)):
                result["problems"].append(f"ring {index}: {missing.group(1)} answers missing in the last round")
    result["ring_frames"] = frames_total
    result["ring_slowdown"] = round(slowest / ring_seconds, 1) if rings else 0.0
    return result


def report(results: list[dict], host: str) -> str:
    lines = ["# Dummy CT scanner: load test results", "", host, "",
             "| Level | CAN nodes | Emulated MCUs (rings) | Wall time | CPU time | Peak memory | CAN side: times slower than real time | Rings: times slower | CAN frames | UART frames | Result |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for r in results:
        lines.append(f"| {r['level']} | {r['can_nodes']} | {r['mcus']} ({r['rings']} x {r['modules_per_ring']}) | {r['wall_s']} s | {r['cpu_s']} s | "
                     f"{r['peak_rss_mb']} MB | {r['can_slowdown']} | {r['ring_slowdown']} | {r.get('can_frames', '-')} | {r['ring_frames']} | "
                     f"{'passed' if not r['problems'] else '; '.join(r['problems'])} |")
    lines += ["", f"Virtual time per level: {results[0]['can_virtual_s']} s on the CAN side, {results[0]['ring_virtual_s']} s per ring. "
              "Wall time includes starting every process and loading the firmware. Peak memory is the sum over the processes "
              "of the largest one in each tree.", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--levels", default=",".join(str(k) for k in LEVELS), help="which built-in levels, e.g. 1,2,3")
    parser.add_argument("--custom", help="one level instead: sensors,modules,rings,servers")
    parser.add_argument("--can-seconds", type=float, default=1.0, help="virtual seconds of the CAN side")
    parser.add_argument("--ring-seconds", type=float, default=0.5, help="virtual seconds of each ring")
    parser.add_argument("--timeout", type=float, default=1800.0, help="give a level up after this many seconds")
    parser.add_argument("--work", type=Path, help="work folder (default: a temporary one, removed afterwards)")
    parser.add_argument("--out", type=Path, default=HERE / "stress-results", help="results file without extension")
    args = parser.parse_args()
    levels = {"custom": tuple(int(v) for v in args.custom.split(","))} if args.custom else {key: LEVELS[int(key)] for key in args.levels.split(",")}
    host = f"Host: {os.cpu_count()} hardware threads, {round(os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 2**30)} GB memory."
    results = []
    with tempfile.TemporaryDirectory(prefix="ct-stress-") as temporary:
        work = args.work or Path(temporary)
        work.mkdir(parents=True, exist_ok=True)
        for level, (sensors, modules, rings, servers) in levels.items():
            print(f"level {level}: {len(generate.AXES) * (2 + sensors)} CAN nodes, {modules * rings} MCUs in {rings} rings ...", flush=True)
            result = run_level(str(level), sensors, modules, rings, servers, args.can_seconds, args.ring_seconds, args.timeout, work)
            results.append(result)
            print(f"  {result['wall_s']} s wall, {result['cpu_s']} s CPU, {result['peak_rss_mb']} MB: "
                  f"{'passed' if not result['problems'] else '; '.join(result['problems'])}", flush=True)
            args.out.with_suffix(".json").write_text(json.dumps({"host": host, "results": results}, indent=2) + "\n", encoding="utf-8")
            args.out.with_suffix(".md").write_text(report(results, host), encoding="utf-8")
            if any("timed out" in problem for problem in result["problems"]):
                print("  a process timed out: stopping here", flush=True)
                break
    print(f"results: {args.out.with_suffix('.md')}")


if __name__ == "__main__":
    main()
