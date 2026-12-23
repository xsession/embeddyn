"""Shared by every test."""
from __future__ import annotations

import os

# A Lab started by a test must not launch the real workspace tools (node servers); the tests that check autostart
# call it themselves with fakes.
os.environ.setdefault("EMBEDDYN_AUTOSTART_SERVICES", "0")
os.environ.setdefault("EMBEDDYN_AUTO_SETUP", "0")          # no test fetches, installs or builds a tool by accident
# Runs of a test's Lab must not go into the run history of the person who tests.
os.environ.setdefault("EMBEDDYN_RUNS_DIR", "off")

# Tests gate on RENODE_BIN; when it is unset, point it at the embeddyn Renode
# fork built in externals/renode (stock Renode lacks the custom platform files
# these tests need, so it deliberately does not count here).
if not os.environ.get("RENODE_BIN"):
    try:
        from embeddyn.mechatronics.devboards import fork_renode_build
        _fork = fork_renode_build()
        if _fork is not None:
            os.environ["RENODE_BIN"] = str(_fork)
    except Exception:
        pass


def pytest_terminal_summary(terminalreporter) -> None:
    """On GitHub each failure also becomes an annotation, readable in the run's summary without opening the log."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    lines = []
    for kind in ("failed", "error"):
        for report in terminalreporter.stats.get(kind, []):
            crash = getattr(getattr(report, "longrepr", None), "reprcrash", None)
            why = crash.message if crash else str(getattr(report, "longrepr", ""))[-600:]
            lines.append(f"{report.nodeid}: {why[:600]}")
    # GitHub keeps ten annotations a step: put several failures in each
    size = max(1, -(-len(lines) // 9))
    for start in range(0, len(lines), size):
        text = "\n\n".join(lines[start:start + size])
        text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        terminalreporter.write_line(f"\n::error title=Tests::{text}")
