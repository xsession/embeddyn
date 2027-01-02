"""Processes for the heavy sums. Each has one thread for its matrix products: with numpy's usual twelve they would only be in each other's way."""
from __future__ import annotations

import multiprocessing
import os
import threading
import time
from concurrent.futures import ProcessPoolExecutor

_THREADS = ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS")


def spare(each: float = 0.7) -> int:
    """How many processes this computer has room for: half its processors, at most 6, and `each` GB of free memory for every one."""
    room = 6
    try:
        with open("/proc/meminfo", encoding="ascii") as file:
            free = next(int(line.split()[1]) for line in file if line.startswith("MemAvailable"))
        room = int(free / 1048576 / each) - 1                    # one more for the process that collects
    except (OSError, StopIteration, ValueError):
        pass                                                     # not Linux: by the processors alone
    return max(1, min(6, (os.cpu_count() or 2) // 2, room))


def _leave_with(parent: int) -> None:
    """A process whose parent was killed would wait for work for ever."""
    def watch() -> None:
        while os.getppid() == parent:
            time.sleep(2)
        os._exit(1)
    threading.Thread(target=watch, daemon=True).start()


def pool(count: int) -> ProcessPoolExecutor:
    """The processes start here, because numpy reads the number of its threads only once, when it is loaded."""
    before = {name: os.environ.get(name) for name in _THREADS}
    os.environ.update(dict.fromkeys(_THREADS, "1"))
    try:
        made = ProcessPoolExecutor(count, mp_context=multiprocessing.get_context("spawn"), initializer=_leave_with, initargs=(os.getpid(),))
        for _ in range(count):                                   # a job without an idle process starts one
            made.submit(os.getpid)
    finally:
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
    return made
