"""The drive behind a pipe, as the burning program wodim (cdrecord) reaches drives of other computers: no root, no driver.

    RSH=<the script of connect.remote()> wodim dev=REMOTE:disc@lab:0,0,0 -v image.iso

wodim starts what RSH names instead of a remote shell, and sends its commands as short lines with the data behind them. The script
leads them to the drive that is on (iscsi.Server)."""
from __future__ import annotations

from typing import BinaryIO

from .mmc import Unit

MOST = 1 << 20


def serve(unit: Unit, come: BinaryIO, go: BinaryIO) -> None:
    def number() -> int:
        return int(come.readline(64) or b"0")

    def answer(value: int, more: bytes = b"") -> None:
        go.write(b"A%d\n" % value + more)
        go.flush()
    while True:
        what = come.read(1)
        if not what:
            return
        if what == b"S":
            size, flags, long, senses, _ = (number() for _ in range(5))
            if not (0 < long <= 16 and 0 <= size <= MOST):
                return
            cdb = come.read(long)
            data = come.read(size) if size and not flags & 1 else b""
            status, back, sense = unit.execute(cdb, data)
            back, sense = back[:size] if flags & 1 else b"", sense[:senses]
            done = len(back) if flags & 1 else size if not status else 0
            answer(done, b"%d\n0\n%d\n%d\n" % (1 if status else 0, status, len(sense)) + sense + back)
            continue
        line = come.readline(256).strip()
        if what == b"O":
            answer(0, b"0\n0\n0\n0\n")
        elif what == b"T":                                       # which bus, target and unit is meant: there is one
            for _ in range(3):
                number()
            answer(1)
        elif what in b"DM":
            answer(min(65536, int(line or b"0")))
        elif what == b"V":
            text = {b"0": b"1.0", b"1": b"EMBEDDYN"}.get(line, b"drive")
            answer(len(text) + 1, text + b"\0")
        elif what == b"B":
            answer(int(line.split(b"\n")[0] or b"0") == 0)
        elif what == b"I":
            answer(7)
        else:
            answer(0)
