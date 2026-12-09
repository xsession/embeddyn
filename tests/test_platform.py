"""terminate_tree stops a process and the children it started, on every platform."""
import subprocess
import sys
import time

import psutil

from embeddyn.proctree import terminate_tree

CHILD = "import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); time.sleep(60)"


def test_terminate_tree_stops_children():
    parent = subprocess.Popen([sys.executable, "-c", CHILD])
    deadline = time.monotonic() + 10
    children = []
    while time.monotonic() < deadline and not children:
        children = psutil.Process(parent.pid).children(recursive=True)
        time.sleep(0.05)
    assert children, "the grandchild did not start"
    terminate_tree(parent.pid, timeout=5)
    parent.wait(timeout=5)
    for child in children:
        assert not child.is_running() or child.status() == psutil.STATUS_ZOMBIE


def test_terminate_tree_ignores_missing_process():
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    terminate_tree(proc.pid, timeout=1)


def test_zephyr_sdk_asset_per_host():
    from embeddyn.init import zephyr_sdk_asset
    assert zephyr_sdk_asset("0.17.0", "Linux", "x86_64") == "zephyr-sdk-0.17.0_linux-x86_64_minimal.tar.xz"
    assert zephyr_sdk_asset("0.17.0", "Darwin", "arm64") == "zephyr-sdk-0.17.0_macos-aarch64_minimal.tar.xz"
    assert zephyr_sdk_asset("0.17.0", "Windows", "AMD64") == "zephyr-sdk-0.17.0_windows-x86_64_minimal.7z"
