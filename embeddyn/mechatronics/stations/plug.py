"""Plugs a USB device of another computer into this one. The Lab starts it with the administrator's rights (pkexec), because only those may
do so; it does nothing else:

    /usr/bin/python3 -I plug.py PORT BUS

It asks the USB/IP server behind PORT of this computer for the device at BUS, and hands that connection to the kernel (vhci-hcd). A board
that restarts is unplugged for USB: it is fetched again. When the standard input ends, the device is given back."""
import os
import re
import select
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

HUB = Path("/sys/devices/platform/vhci_hcd.0")
FREE = 4                                                 # VDEV_ST_NULL of the kernel
SUPER = 5                                                # USB_SPEED_SUPER: such devices have ports of their own


def exactly(link, size):
    come = b""
    while len(come) < size:
        part = link.recv(size - len(come))
        if not part:
            raise OSError("the other computer ended the connection")
        come += part
    return come


def fetch(port, bus):
    """(connection, device id, speed) of the device."""
    link = socket.create_connection(("127.0.0.1", port), timeout=15)
    try:
        link.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        link.sendall(struct.pack(">HHI", 0x0111, 0x8003, 0) + bus.encode().ljust(32, b"\0"))
        if struct.unpack(">HHI", exactly(link, 8))[2]:
            raise OSError("the other computer does not give the device: is it still plugged in, and not in use by a third one?")
        busnum, devnum, speed = struct.unpack_from(">III", exactly(link, 312), 288)
        link.settimeout(None)
        return link, busnum << 16 | devnum, speed
    except BaseException:
        link.close()
        raise


def ports():
    """{number: (kind of port, state)}"""
    rows = [r.split() for r in (HUB / "status").read_text().splitlines()]
    return {int(r[1]): (r[0], int(r[2])) for r in rows if r and r[0] in ("hs", "ss")}


def attach(port, bus):
    link, device, speed = fetch(port, bus)
    with link:                                           # the kernel keeps its own hold on it
        kind = "ss" if speed >= SUPER else "hs"
        for number, (one, state) in ports().items():
            if one == kind and state == FREE:
                (HUB / "attach").write_text(f"{number} {link.fileno()} {device} {speed}")
                return number
    raise OSError("all ports of vhci-hcd are taken")


def main(port, bus):
    if not HUB.exists():
        subprocess.run(["/sbin/modprobe", "vhci-hcd"], check=True)
    mine = attach(port, bus)
    print("plugged", flush=True)
    try:
        while True:
            if select.select([sys.stdin], [], [], 1)[0] and not os.read(0, 64):
                return
            if mine is not None and ports()[mine][1] == FREE:
                mine = None
                print("lost", flush=True)
            if mine is None:
                try:
                    mine = attach(port, bus)
                    print("plugged", flush=True)
                except OSError:
                    time.sleep(1)
    finally:
        if mine is not None and ports()[mine][1] != FREE:
            (HUB / "detach").write_text(str(mine))


if __name__ == "__main__":
    if len(sys.argv) != 3 or not re.match(r"^\d+-\d+(\.\d+)*$", sys.argv[2]):
        sys.exit("usage: plug.py PORT BUS")
    try:
        main(int(sys.argv[1]), sys.argv[2])
    except (OSError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
