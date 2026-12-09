"""Stop a process and everything it started, on Windows, macOS and Linux.

POSIX callers start tools with ``start_new_session=True`` and signal the process group. Windows has no
process groups for this, and ``Popen.terminate`` stops only the leader (Renode's dotnet host, a shell
wrapper), so the children are found and stopped through psutil instead.
"""
from __future__ import annotations

import os
import signal

import psutil


def terminate_tree(pid: int, timeout: float = 10.0) -> None:
    """Terminate ``pid`` and its descendants; kill whatever is left after ``timeout`` seconds."""
    try:
        root = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    try:
        procs = root.children(recursive=True) + [root]
    except psutil.NoSuchProcess:
        procs = [root]
    for proc in procs:
        try:
            proc.terminate()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(procs, timeout=timeout)
    for proc in alive:
        try:
            proc.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(alive, timeout=5)


def signal_tree(pid: int, number: int = signal.SIGTERM) -> None:
    """Send a stop request to a tool started in its own session (POSIX) or to its process tree."""
    if os.name == "posix":
        try:
            os.killpg(pid, number)
            return
        except OSError:
            pass                                  # not a group leader: fall back to the process itself
        os.kill(pid, number)
        return
    try:
        root = psutil.Process(pid)
        procs = root.children(recursive=True) + [root]
    except psutil.NoSuchProcess:
        return
    for proc in procs:
        try:
            proc.terminate()
        except psutil.NoSuchProcess:
            pass
