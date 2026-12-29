"""The drive over the network by iSCSI, which Windows, Linux and others can use as a drive of their own without anything of this program.

It listens on this computer only. For the address of another network a password (CHAP) is needed, and whoever has it can write the discs
that are put into this drive, nothing else."""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import secrets
import socket
import struct
import threading
from typing import Any

from .media import DiscError
from .mmc import Unit

PORT, NAME, USER = 3260, "iqn.2026-12.local.embeddyn:disc-writer", "embeddyn"
SEGMENT, BURST = 65536, 262144


def _pad(n: int) -> int:
    return -n % 4


class _Closed(Exception):
    pass


class _Session:
    def __init__(self, server: "Server", link: socket.socket) -> None:
        self.server, self.link = server, link
        self.status, self.expect, self.segment = 1, 1, 8192
        self.immediate = True
        self.known, self.challenge, self.tag = not server.password, b"", 0
        self.discovery = False

    # -- packets
    def _take(self, size: int) -> bytes:
        out = bytearray()
        while len(out) < size:
            got = self.link.recv(min(size - len(out), 1 << 18))
            if not got:
                raise _Closed
            out += got
        return bytes(out)

    def packet(self) -> tuple[bytes, bytes]:
        head = self._take(48)
        size = int.from_bytes(head[5:8], "big")
        if size > BURST + 65536:
            raise _Closed
        self._take(head[4] * 4)
        data = self._take(size + _pad(size))[:size]
        return head, data

    def send(self, op: int, flags: int, tag: int, data: bytes = b"", *, b2: bytes = b"\0\0", lun: bytes = bytes(8), words: tuple[int, ...] = (), stat: bool = True, target: int = 0xFFFFFFFF) -> None:
        """``words``: the last three words of the head (or all after the sequence numbers)."""
        head = bytes([op, flags]) + b2 + b"\0" + len(data).to_bytes(3, "big") + lun + struct.pack(">II", tag, target)
        head += struct.pack(">III", self.status if stat else 0, self.expect, (self.expect + 32) & 0xFFFFFFFF)
        head += b"".join(struct.pack(">I", w & 0xFFFFFFFF) for w in words)
        self.link.sendall(head.ljust(48, b"\0") + data + bytes(_pad(len(data))))
        if stat:
            self.status = (self.status + 1) & 0xFFFFFFFF

    # -- signing in
    def login(self) -> bool:
        asked: dict[str, str] = {}
        while True:
            head, data = self.packet()
            if head[0] & 0x3F != 0x03:
                return False
            tag = int.from_bytes(head[16:20], "big")
            self.expect = int.from_bytes(head[24:28], "big")
            now, to, go = head[1] >> 2 & 3, head[1] & 3, bool(head[1] & 0x80)
            keys = dict(p.split("=", 1) for p in data.decode("utf-8", "replace").split("\0") if "=" in p)
            asked.update(keys)
            self.discovery = asked.get("SessionType") == "Discovery"
            answer, refused = {}, 0
            if now == 0:
                refused = self._sign_in(keys, answer)
                if not self.known:
                    go = False
            if not self.discovery and asked.get("TargetName", NAME) != NAME:
                refused = 0x0203
            if now == 1 and not self.known:
                refused = 0x0201
            answer.update(self._agree(keys))
            if refused:
                self._login_answer(head, tag, 0, 0, False, {}, refused)
                return False
            self._login_answer(head, tag, now, to, go, answer, 0)
            if go and to == 3:
                return True

    def _login_answer(self, head: bytes, tag: int, now: int, to: int, go: bool, keys: dict[str, str], refused: int) -> None:
        data = b"".join(f"{k}={v}".encode() + b"\0" for k, v in keys.items())
        out = bytes([0x23, (0x80 | to if go else 0) | now << 2, 0, 0, 0]) + len(data).to_bytes(3, "big") + head[8:14] + struct.pack(">H", 1 if go and to == 3 else 0) + struct.pack(">I", tag) + bytes(4)
        out += struct.pack(">III", self.status, self.expect, self.expect + 32) + struct.pack(">H", refused)
        self.link.sendall(out.ljust(48, b"\0") + data + bytes(_pad(len(data))))
        self.status += 1

    def _sign_in(self, keys: dict[str, str], answer: dict[str, str]) -> int:
        if "AuthMethod" in keys:
            offered = keys["AuthMethod"].split(",")
            if self.server.password:
                if "CHAP" not in offered:
                    return 0x0201
                answer["AuthMethod"] = "CHAP"
            else:
                answer["AuthMethod"] = "None"
        if self.server.password and "CHAP_A" in keys:
            if "5" not in keys["CHAP_A"].split(","):
                return 0x0201
            self.challenge, self.tag = secrets.token_bytes(16), secrets.randbelow(256)
            answer.update(CHAP_A="5", CHAP_I=str(self.tag), CHAP_C="0x" + self.challenge.hex())
        if self.server.password and "CHAP_R" in keys:
            right = hashlib.md5(bytes([self.tag]) + self.server.password.encode() + self.challenge).hexdigest()
            given = keys["CHAP_R"].lower().removeprefix("0x")
            if not self.challenge or keys.get("CHAP_N") != USER or not hmac.compare_digest(right, given):
                return 0x0201
            self.known, self.challenge = True, b""
        return 0

    def _agree(self, keys: dict[str, str]) -> dict[str, str]:
        out = {}
        fixed = {"HeaderDigest": "None", "DataDigest": "None", "MaxConnections": "1", "InitialR2T": "Yes", "MaxOutstandingR2T": "1", "ErrorRecoveryLevel": "0", "DataPDUInOrder": "Yes", "DataSequenceInOrder": "Yes",
                 "IFMarker": "No", "OFMarker": "No", "DefaultTime2Wait": "0", "DefaultTime2Retain": "0"}
        for k, v in keys.items():
            if k in fixed:
                out[k] = fixed[k]
            elif k == "ImmediateData":
                self.immediate = v == "Yes"
                out[k] = v
            elif k == "MaxRecvDataSegmentLength":
                self.segment = max(512, min(SEGMENT, int(v)))
                out[k] = str(SEGMENT)
            elif k in ("MaxBurstLength", "FirstBurstLength"):
                out[k] = str(min(BURST if k[0:2] == "Ma" else SEGMENT, int(v)))
        if "TargetName" in keys:
            out["TargetPortalGroupTag"] = "1"
        return out

    # -- after that
    def run(self) -> None:
        self.link.settimeout(30)
        if not self.login():
            return
        self.link.settimeout(None)
        while True:
            head, data = self.packet()
            op, tag, now = head[0] & 0x3F, int.from_bytes(head[16:20], "big"), bool(head[0] & 0x40)
            if op not in (0x05,) and not now:
                self.expect = (int.from_bytes(head[24:28], "big") + 1) & 0xFFFFFFFF
            if op == 0x01 and not self.discovery:
                self._command(head, data, tag)
            elif op == 0x00:
                if tag != 0xFFFFFFFF:
                    self.send(0x20, 0x80, tag, data)
            elif op == 0x02:
                self.send(0x22, 0x80, tag)
            elif op == 0x04:
                keys = dict(p.split("=", 1) for p in data.decode("utf-8", "replace").split("\0") if "=" in p)
                text = b""
                if "SendTargets" in keys:
                    host, port = self.link.getsockname()[:2]
                    host = f"[{host}]" if ":" in host else host
                    text = f"TargetName={NAME}\0TargetAddress={host}:{port},1\0".encode()
                self.send(0x24, 0x80, tag, text)
            elif op == 0x06:
                self.send(0x26, 0x80, tag)
                return
            else:
                self.send(0x3F, 0x80, 0xFFFFFFFF, head, b2=b"\x05\0")

    def _command(self, head: bytes, data: bytes, tag: int) -> None:
        reads, writes, want, lun, cdb = bool(head[1] & 0x40), bool(head[1] & 0x20), int.from_bytes(head[20:24], "big"), head[8:16], head[32:48]
        if want > 1 << 25:
            raise _Closed
        if writes:
            got = bytearray(data)
            turn = 0
            while len(got) < want:                                     # ask for the rest, piece by piece
                size = min(BURST, want - len(got))
                self.send(0x31, 0x80, tag, lun=lun, words=(turn, len(got), size), stat=False, target=turn + 1)
                turn, end = turn + 1, len(got) + size
                while len(got) < end:
                    more, part = self.packet()
                    if more[0] & 0x3F != 0x05 or not part or int.from_bytes(more[40:44], "big") != len(got):
                        raise _Closed
                    got += part
            data = bytes(got)
        if any(lun):
            status, back, sense = (0, bytes([0x7F]) + bytes(35), b"") if cdb[0] == 0x12 else (2, b"", bytes([0x70, 0, 5, 0, 0, 0, 0, 10, 0, 0, 0, 0, 0x25, 0, 0, 0, 0, 0]))
        else:
            status, back, sense = self.server.unit.execute(cdb, data if writes else b"")
        back = back[:want] if reads else b""
        for n, at in enumerate(range(0, len(back), self.segment)):
            part = back[at:at + self.segment]
            self.send(0x25, 0x80 if at + len(part) == len(back) else 0, tag, part, lun=lun, words=(n, at, 0), stat=False)
        count, left = -(-len(back) // self.segment), want - (len(back) if reads else want if writes else 0)
        self.send(0x21, 0x80 | (2 if left else 0), tag, struct.pack(">H", len(sense)) + sense if sense else b"", b2=bytes([0, status]), target=0, words=(count, 0, left))


def _direct(unit: Unit, link: socket.socket) -> None:
    """The commands of shim/drive.c."""
    come = link.makefile("rb")
    while len(head := come.read(23)) == 23 and head[:1] == b"E":
        way, long, size = head[1], head[2], int.from_bytes(head[19:23], "big")
        if long > 16 or size > 1 << 25:
            return
        data = come.read(size) if way == 2 else b""
        if way == 2 and len(data) != size:
            return
        status, back, sense = unit.execute(head[3:19], data)
        back = back[:size] if way == 1 else b""
        link.sendall(bytes([status, len(sense)]) + len(back).to_bytes(4, "big") + sense + back)


def _lines(unit: Unit, link: socket.socket) -> None:
    from .rscsi import serve
    serve(unit, link.makefile("rb"), link.makefile("wb"))


class Server:
    """A drive that waits for computers. ``host`` other than this computer's own needs a password of 12 to 16 characters."""

    def __init__(self, unit: Unit, host: str = "127.0.0.1", port: int = PORT, password: str = "") -> None:
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            raise DiscError(f"{host!r} is not an address") from None
        if not address.is_loopback:
            if address.is_unspecified or not (address.is_private or address in ipaddress.ip_network("100.64.0.0/10")):
                raise DiscError("choose this computer's address in a private network or a VPN")
            if not 12 <= len(password) <= 16:
                raise DiscError("a drive that others can reach needs a password of 12 to 16 characters")
        self.unit, self.password, self.host, self.local = unit, password, host, address.is_loopback and not password
        self.socket = socket.socket(socket.AF_INET6 if address.version == 6 else socket.AF_INET, socket.SOCK_STREAM)
        if os.name != "nt":                                             # on Windows this would let another program take the port
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.socket.bind((host, port))
        except OSError as error:
            self.socket.close()
            raise DiscError(f"port {port} at {host} cannot be used: {error.strerror}") from None
        self.port = self.socket.getsockname()[1]
        self.socket.listen(4)
        self.links: set[socket.socket] = set()
        self.stopped = False
        threading.Thread(target=self._wait, name="disc-iscsi", daemon=True).start()

    def _wait(self) -> None:
        while not self.stopped:
            try:
                link, _ = self.socket.accept()
            except OSError:
                return
            if len(self.links) >= 8:
                link.close()
                continue
            link.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.links.add(link)
            threading.Thread(target=self._serve, args=(link,), daemon=True).start()

    def _serve(self, link: socket.socket) -> None:
        try:
            first = link.recv(1, socket.MSG_PEEK)
            if first in (b"E", b"O") and self.local:                       # a program of this computer, by the library of shim/ or as wodim's remote drive
                _direct(self.unit, link) if first == b"E" else _lines(self.unit, link)
            else:
                _Session(self, link).run()
        except (_Closed, OSError, ValueError, struct.error):
            pass
        finally:
            self.links.discard(link)
            link.close()

    def stop(self) -> None:
        self.stopped = True
        try:                                                            # wakes the thread that waits for the next one
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.socket.close()
        for link in list(self.links):
            try:
                link.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def about(self) -> dict[str, Any]:
        return {"host": self.host, "port": self.port, "name": NAME, "user": USER if self.password else "", "computers": len(self.links), "local": self.local}
