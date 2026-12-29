"""Choosing modules in a terminal: `embeddyn modules choose`, and the installer where no browser can open.

Only the standard library, because the installer runs it before anything is installed.
"""
from __future__ import annotations

import sys
from typing import Any, Callable

from .modules import BY_ID, MODULES, ModuleError, resolve


def show(status: dict[str, Any], picked: set[str], write: Callable[[str], None] = print) -> None:
    group = ""
    for number, row in enumerate(status["modules"], 1):
        if row["group"] != group:
            group = row["group"]
            write(f"\n{group}")
        size = f" ({row['mb']} MB)" if row["mb"] else ""
        state = f" - {row['problem']}" if row["problem"] else size
        write(f"  {number:>2} [{'x' if row['id'] in picked else ' '}] {row['title']}: {row['about']}{state}")
    write("\nSets: " + ", ".join(p["id"] for p in status["presets"]))


def ask(status: dict[str, Any], read: Callable[[str], str] = input, write: Callable[[str], None] = print) -> list[str] | None:
    """The chosen modules, or None when the person gave up."""
    rows = status["modules"]
    can = {r["id"] for r in rows if not r["problem"]}
    picked = set(resolve(["recommended"])) if not status["asked"] else {r["id"] for r in rows if r["chosen"]}
    picked &= can
    while True:
        show(status, picked, write)
        try:
            answer = read("Numbers turn modules on or off, a set replaces the choice, Enter installs, q leaves: ").strip().lower()
        except EOFError:
            return None
        if not answer:
            return resolve(picked)
        if answer in ("q", "quit"):
            return None
        for word in answer.replace(",", " ").split():
            if word.isdigit() and 1 <= int(word) <= len(rows):
                name = rows[int(word) - 1]["id"]
            else:
                name = word
            if name in BY_ID:
                if name not in can:
                    write(f"{BY_ID[name].title}: {next(r['problem'] for r in rows if r['id'] == name)}")
                elif not BY_ID[name].fixed:
                    picked ^= {name}
                continue
            try:
                picked = set(resolve([name])) & can
            except ModuleError:
                write(f"{word!r} is no number from 1 to {len(MODULES)} and no set")


def possible() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()
