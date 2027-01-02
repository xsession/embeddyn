"""The code has to be readable for the oldest Python that pyproject.toml names, also when it is tested with a newer one."""
from __future__ import annotations

import sys
import tokenize
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def newer_strings(path: Path) -> list[str]:
    """f-strings that only Python 3.12 reads: the same quotes inside as outside, or a backslash in the braces."""
    open_, found = [], []
    with path.open("rb") as file:
        for token in tokenize.tokenize(file.readline):
            kind = tokenize.tok_name[token.type]
            if kind in ("FSTRING_START", "STRING") and open_:
                body = token.string.lstrip("rRbBfFuU")
                if "\\" in token.string or any(q in token.string if len(q) == 1 else body.startswith(q) for q in open_):
                    found.append(f"{path.relative_to(ROOT)}:{token.start[0]}")
            if kind == "FSTRING_START":
                open_.append(token.string.lstrip("rRbBfFuU"))
            elif kind == "FSTRING_END":
                open_.pop()
    return found


@pytest.mark.skipif(sys.version_info < (3, 12), reason="an older Python does not even load such a file")
def test_f_strings_are_readable_for_python_3_10():
    assert [line for path in sorted((ROOT / "embeddyn").rglob("*.py")) for line in newer_strings(path)] == []
