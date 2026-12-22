"""The level a tool wrote into its own line.

OpenOCD, Zephyr's host tools and many compilers write everything to stderr: the stream says nothing about how bad a
line is, the text does.
"""

from __future__ import annotations

import re

_LEVELS = {"E": "ERROR", "F": "ERROR", "C": "ERROR", "A": "ERROR", "W": "WARNING", "I": "INFO", "N": "INFO", "D": "DEBUG", "T": "DEBUG", "V": "DEBUG"}
_WORD = r"(?P<level>err(?:or)?|fatal|crit(?:ical)?|warn(?:ing)?|wrn|info|inf|notice|debug|dbg|trace|noisy|verbose)"
_PATTERNS = [re.compile(pattern, re.IGNORECASE) for pattern in (
    rf"^(?:[\d:.,\-/T ]+\s*)?[\[<(]\s*{_WORD}\s*[\]>)]",        # Renode "12:00:00.12 [WARNING] cpu:", "<err> i2c:"
    rf"^\[[\d:., ]+\]\s*[\[<(]?{_WORD}[\]>)]?\b",                # Zephyr "[00:00:01.250,000] <wrn> can: ..."
    rf"^{_WORD}\s*:",                                            # OpenOCD "Info : ", "Error: "
    r"^(?P<level>[EWIDV]) \(\d+\) [\w.\-]+:",                    # ESP-IDF "E (312) wifi: ..."
    rf"^\S+:\d+(?::\d+)?: (?:fatal )?{_WORD}\s*:",               # compiler "main.c:12:3: error: ..."
    rf"^[\w./\-]+: (?:fatal )?{_WORD}\s*:",                      # "ld: error: ..."
)]
_BAD = re.compile(r"^Traceback \(most recent call last\)|^\w*(?:Error|Exception)\b|\bsegmentation fault\b|\bcore dumped\b|"
                  r"\bassert(?:ion)?\b.*\bfailed\b|\bFATAL ERROR\b|\bHARD FAULT\b", re.IGNORECASE)


def detect_level(line: str, default: str = "INFO") -> str:
    for pattern in _PATTERNS:
        if match := pattern.search(line):
            return _LEVELS[match["level"][0].upper()] if match["level"].lower() != "noisy" else "DEBUG"
    return "ERROR" if _BAD.search(line) else default
