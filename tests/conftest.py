"""Shared by every test."""
from __future__ import annotations

import os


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
