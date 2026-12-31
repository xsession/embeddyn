"""Processes for the heavy sums. Each has one thread for its matrix products: with numpy's usual twelve they would only be in each other's way."""
from __future__ import annotations

import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor

_THREADS = ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS")


def pool(count: int) -> ProcessPoolExecutor:
    """The processes start here, because numpy reads the number of its threads only once, when it is loaded."""
    before = {name: os.environ.get(name) for name in _THREADS}
    os.environ.update(dict.fromkeys(_THREADS, "1"))
    try:
        made = ProcessPoolExecutor(count, mp_context=multiprocessing.get_context("spawn"))
        for _ in range(count):                                   # a job without an idle process starts one
            made.submit(os.getpid)
    finally:
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
    return made
