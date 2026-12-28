"""Works through a fan study: ``python -m embeddyn.mechatronics.fans.worker FOLDER``.

It runs what is waiting on the graphics card, one after another, then lets the search add fans until it has made as many as it may.
One study at a time has the card. A file ``halt`` in the folder ends it at once; it goes on where it stopped when it is started again.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterator

from .. import fans
from . import search


def _numbers(value: Any) -> Iterator[float]:
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        for v in value:
            yield from _numbers(v)
    elif isinstance(value, (int, float)):
        yield float(value)


def fastest_card(program: str) -> str:
    """The name of the graphics card that does the most."""
    try:
        cards = json.loads(subprocess.run([program, "cards", "--json", "--speed"], capture_output=True, text=True, timeout=180, check=False).stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return ""
    def speed(card: dict[str, Any]) -> tuple[float, bool]:
        return max((float(v) for v in _numbers(card.get("speeds"))), default=0.0), card.get("kind") == "discrete"
    return str(max(cards, key=speed)["name"]) if cards else ""


class Worker:
    def __init__(self, path: Path) -> None:
        self.path, self.state = path, {"pid": os.getpid(), "since": time.time(), "what": "", "pace": {}}
        self.card = fans.Lock(fans.folder() / ".card.lock")

    def say(self, what: str, **more: Any) -> None:
        self.state.update(what=what, **more)
        fans.write(self.path / "worker.json", self.state)

    def halted(self) -> bool:
        return (self.path / "halt").exists()

    def waiting(self) -> list[str]:
        plan = json.loads((self.path / "plan.json").read_text(encoding="utf-8"))
        return [r["name"] for r in plan["runs"] if not fans.finished(self.path, r["name"]) and not (self.path / "runs" / f"{r['name']}.failed").exists()]

    def batch(self) -> None:
        program = fans.solver()
        if program is None:
            raise fans.FanError("the flow solver is not built yet")
        while not self.card.take(2.0):
            self.say("waits for another study that has the graphics card")
            if self.halted():
                return
        try:
            chosen = fans.load(self.path)["card"] or self.state.get("card") or fastest_card(program)
            self.say("simulates", card=chosen)
            env = {**os.environ, **({"CFD_SOLVE_GPU": chosen} if chosen else {})}
            with open(self.path / "batch.log", "ab") as log:
                child = subprocess.Popen([program, "batch", str(self.path)], stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env)
                try:
                    while child.poll() is None:
                        if self.halted():
                            (self.path / "stop").touch()          # again and again: the solver removes an old one as it begins
                        time.sleep(0.5)
                finally:
                    if child.poll() is None:
                        (self.path / "stop").touch()
                        child.wait(20)
            if child.returncode:
                raise fans.FanError(f"the solver ended with {child.returncode}: {(self.path / 'batch.log').read_text(errors='replace')[-300:]}")
        finally:
            self.card.release()

    def propose(self) -> bool:
        """Let the search add a fan. False when it is at its end."""
        self.say("chooses the next fan")
        doc = fans.load(self.path)
        plan = doc["search"]
        made = sum(1 for f in doc["fans"] if f.get("by") == "search")
        if not plan["on"] or made >= plan["runs"]:
            return False
        base = doc["fans"][0]["id"]
        found = fans.rows(self.path)
        if base not in fans.compare(doc, found)["fans"]:
            if any(q["fan"] == base and q["kind"] == "noise" and len(q) == 2 for q in doc["queue"]):
                raise fans.FanError("the first fan has no result, and the others are held against it")
            with fans.changing(self.path) as doc:
                fans.queue(doc, base)
                fans.sync(self.path, doc)
            return True
        chosen = search.propose(doc, found, seed=made + 1)
        if chosen is None:
            return False
        with fans.changing(self.path) as doc:
            key = fans.new_id(doc, f"s{made + 1:02d}")
            doc["fans"].append({"id": key, "by": "search", **chosen})
            fans.queue(doc, key)
            fans.sync(self.path, doc)
        return True

    def work(self) -> None:
        with fans.changing(self.path) as doc:
            fans.sync(self.path, doc)
        while not self.halted():
            if self.waiting():
                self.batch()
            elif not self.propose():
                break


def main(path: Path) -> int:
    lock = fans.Lock(path / ".worker.lock")
    if not lock.take():
        print("another process is at this study", file=sys.stderr)
        return 1
    signal.signal(signal.SIGTERM, lambda *_: (path / "halt").touch())
    worker = Worker(path)
    try:
        worker.say("begins", error="")
        worker.work()
        worker.say("")
        return 0
    except Exception as error:                                    # noqa: BLE001  (the Lab shows it)
        worker.say("", error=str(error) or type(error).__name__)
        raise
    finally:
        (path / "halt").unlink(missing_ok=True)
        lock.release()


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve()))
