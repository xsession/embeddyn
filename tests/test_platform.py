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


def test_renode_portable_asset_per_host():
    from embeddyn.init import renode_portable_assets
    linux = renode_portable_assets("1.15.0+20240414gitf47548cef", "Linux", "x86_64")
    assert linux[0] == ("renode-1.15.0+20240414gitf47548cef.linux-portable-dotnet.tar.gz", "tar.gz")
    arm = renode_portable_assets("1.15.0+20240414gitf47548cef", "Linux", "aarch64")
    assert arm[0][1] == "tar.gz" and "linux-arm64-portable" in arm[0][0] and len(arm) == 2
    assert renode_portable_assets("1.15.0+20240414gitf47548cef", "Windows", "AMD64") == [
        ("renode-1.15.0+20240414gitf47548cef.windows-portable.zip", "zip"),
        ("renode-latest.windows-portable.zip", "zip")]
    assert renode_portable_assets("1.15.0+20240414gitf47548cef", "Darwin", "arm64") == [
        ("renode-1.15.0+20240414gitf47548cef.osx-arm64-portable.dmg", "dmg"),
        ("renode-latest.osx-arm64-portable.dmg", "dmg")]
    assert renode_portable_assets("1.15.0+20240414gitf47548cef", "Darwin", "x86_64") == []
