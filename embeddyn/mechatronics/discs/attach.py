"""Plugs the emulated drive of this computer into its own system. The Lab starts it with the administrator's rights (pkexec), because only
those may do so; it does nothing else:

    /usr/bin/python3 -I attach.py PORT

It connects to the drive that waits on PORT of this computer (USB/IP), and hands that connection to the kernel (vhci-hcd)."""
import socket
import struct
import subprocess
import sys
from pathlib import Path

HUB = Path("/sys/devices/platform/vhci_hcd.0")


def main(port: int, host: str = "127.0.0.1") -> None:
    if not HUB.exists():
        subprocess.run(["/sbin/modprobe", "vhci-hcd"], check=True)
    link = socket.create_connection((host, port), timeout=10)
    link.sendall(struct.pack(">HHI", 0x0111, 0x8003, 0) + b"1-1".ljust(32, b"\0"))
    come = b""
    while len(come) < 320:
        part = link.recv(320 - len(come))
        if not part:
            sys.exit("the drive did not answer")
        come += part
    bus, number, speed = struct.unpack_from(">III", come, 8 + 288)
    link.settimeout(None)
    for row in (HUB / "status").read_text().splitlines():
        words = row.split()
        if words[0] == "hs" and int(words[2]) == 4:                        # a free port for a fast device
            (HUB / "attach").write_text(f"{int(words[1])} {link.fileno()} {bus << 16 | number} {speed}")
            return
    sys.exit("all ports of vhci-hcd are taken")


if __name__ == "__main__":
    main(int(sys.argv[1]), *sys.argv[2:3])
