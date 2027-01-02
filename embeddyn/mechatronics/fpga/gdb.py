"""A GDB server for the processor inside an FPGA design: ``target remote :3335`` from any GDB that knows RISC-V, or from VS Code.

GDB's breakpoints and watchpoints are kept by the debugger, not written into the program, so there may be any number of them. ``load``
writes the program into the FPGA's memory and restarts it. The signals of the design are in reach too: ``monitor signals led``,
``monitor read soc.led``, ``monitor write soc.led 5``, ``monitor stop soc.led == 5``, ``monitor clocks 10``, ``monitor reset``.
"""
from __future__ import annotations

import re
import select
import socket
import shutil
import threading
from pathlib import Path
from typing import Any

from . import FpgaError
from .processor import NAMES, Processor

TARGET = ('<?xml version="1.0"?><!DOCTYPE target SYSTEM "gdb-target.dtd"><target version="1.0"><architecture>riscv:rv32</architecture>'
          '<feature name="org.gnu.gdb.riscv.cpu">' + "".join(f'<reg name="{n}" bitsize="32" type="{ {"ra": "code_ptr", "sp": "data_ptr"}.get(n, "int")}"/>' for n in NAMES)
          + '<reg name="pc" bitsize="32" type="code_ptr"/></feature></target>')
HELP = """signals [PART]          names of the design's signals
read SIGNAL ...         their values
write SIGNAL VALUE
stop [CONDITION]        stop the design when this becomes true: soc.led == 5 && soc.received; alone: the list
unstop NUMBER
clocks [N]              N clocks of the FPGA (GDB shows the place again after stepi or flushregs)
reset                   the FPGA as just loaded
"""


class GdbServer:
    """One GDB at a time, on this computer only. ``port`` 0 takes a free one."""

    def __init__(self, processor: Processor, port: int = 0) -> None:
        self.processor, self.debugger = processor, processor.debugger
        self.listener = socket.create_server(("127.0.0.1", port))
        self.port: int = self.listener.getsockname()[1]
        self.connected = self.closed = False
        self._client: socket.socket | None = None
        threading.Thread(target=self._serve, name="fpga-gdb", daemon=True).start()

    def close(self) -> None:
        self.closed = True
        for sock in (self._client, self.listener):
            try:
                if sock is not None:
                    sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self.listener.close()

    def _serve(self) -> None:
        while not self.closed:
            try:
                self._client, _ = self.listener.accept()
            except OSError:
                return
            self._client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.connected = True
            try:
                with self._client:
                    self._talk(self._client)
            except (OSError, FpgaError):
                pass
            self.connected, self._client = False, None
            try:                                        # its breakpoints go, and the design goes on
                for key in list(self.processor.others):
                    self.processor.set_other(key, None)
            except FpgaError:
                pass

    # packets
    def _talk(self, sock: socket.socket) -> None:
        self.quiet = False                              # no more + for each packet
        self.running = False                            # GDB waits for a stop
        self.processor.pause()
        self.last = "S05"
        buffer = b""
        while not self.closed:
            if self.running:
                status = self.debugger.status()
                if status["stopped"]:
                    self.running = False
                    self._stopped(sock, status)
            if not buffer and not select.select([sock], [], [], 0.005 if self.running else 0.5)[0]:
                continue
            if not buffer or not self._whole(buffer):
                more = sock.recv(65536)
                if not more:
                    return
                buffer += more
            while buffer:
                if buffer[:1] == b"\x03":
                    buffer = buffer[1:]
                    if self.running:
                        self.processor.pause()
                        self.running = False
                        self.last = "T02thread:1;"
                        self._send(sock, self.last)
                elif buffer[:1] != b"$":
                    buffer = buffer[1:]                 # + and -
                elif not self._whole(buffer):
                    break
                else:
                    end = buffer.index(b"#")
                    packet, buffer = buffer[1:end], buffer[end + 3:]
                    if not self.quiet:
                        sock.sendall(b"+")
                    try:
                        answer = self._answer(packet)
                    except (FpgaError, ValueError, IndexError):
                        answer = "E01"
                    if answer == "detach":
                        self._send(sock, "OK")
                        self.debugger.run()
                        return
                    if answer == "kill":
                        return
                    if answer is not None:
                        self._send(sock, answer)
                    if packet == b"QStartNoAckMode":
                        self.quiet = True

    @staticmethod
    def _whole(buffer: bytes) -> bool:
        end = buffer.find(b"#")
        return buffer[:1] != b"$" or 0 <= end <= len(buffer) - 3

    @staticmethod
    def _send(sock: socket.socket, text: str) -> None:
        data = re.sub(rb"[#$}*]", lambda m: b"}" + bytes([m[0][0] ^ 0x20]), text.encode())
        sock.sendall(b"$" + data + b"#" + f"{sum(data) & 255:02x}".encode())

    def _stopped(self, sock: socket.socket, status: dict[str, Any]) -> None:
        why, extra = status["why"], ""
        if why == "guard":
            kind = next((v[0] for v in self.processor.others.values() if not isinstance(v, int) and v[1] <= status["address"] + 3 and status["address"] < v[2]), "w")
            extra = f"{ {'w': 'watch', 'r': 'rwatch', 'a': 'awatch'}[kind]}:{status['address']:x};"
        if why == "break":
            self._say(sock, f"The design stopped at clock {status['clock']}: {self.debugger.breaks.get(status['id'], {}).get('text', '')}\n")
        self.last = f"T{4 if why == 'trap' else 5:02x}{extra}thread:1;"
        self._send(sock, self.last)

    def _say(self, sock: socket.socket, text: str) -> None:
        self._send(sock, "O" + text.encode().hex())

    # what GDB asks
    def _answer(self, packet: bytes) -> str | None:
        p, d = self.processor, self.debugger
        text = packet.decode("latin-1")
        head, rest = text[:1], text[1:]
        if text.startswith("qSupported"):
            return "PacketSize=4000;qXfer:features:read+;QStartNoAckMode+;vContSupported+"
        if text == "QStartNoAckMode":
            return "OK"
        if text.startswith("qXfer:features:read:target.xml:"):
            start, count = (int(v, 16) for v in text.rpartition(":")[2].split(","))
            return ("m" if start + count < len(TARGET) else "l") + TARGET[start:start + count]
        if text.startswith("qRcmd,"):
            return self._command(bytes.fromhex(text[6:]).decode()).encode().hex() or "OK"
        if text in ("qC", "qfThreadInfo", "qsThreadInfo", "qAttached"):
            return {"qC": "QC1", "qfThreadInfo": "m1", "qsThreadInfo": "l", "qAttached": "1"}[text]
        if head in "HT":
            return "OK"
        if head == "?":
            return self.last
        if head == "g":
            return "".join(v.to_bytes(4, "little").hex() for v in p.registers())
        if head == "G":
            for n in range(33):
                self._set(n, int.from_bytes(bytes.fromhex(rest[8 * n:8 * n + 8]), "little"))
            return "OK"
        if head == "p":
            return p.registers()[int(rest, 16)].to_bytes(4, "little").hex() if int(rest, 16) < 33 else "E01"
        if head == "P":
            n, value = rest.split("=")
            self._set(int(n, 16), int.from_bytes(bytes.fromhex(value), "little"))
            return "OK"
        if head == "m":
            at, count = (int(v, 16) for v in rest.split(","))
            return p.read(at, count).hex()
        if head in "MX":
            where, data = packet[1:].split(b":", 1)
            at, count = (int(v, 16) for v in where.split(b","))
            values = bytes.fromhex(data.decode()) if head == "M" else re.sub(rb"}(.)", lambda m: bytes([m[1][0] ^ 0x20]), data, flags=re.S)
            if len(values) != count:
                return "E01"
            p.write(at, values)
            return "OK"
        if text == "vCont?":
            return "vCont;c;C;s;S"
        if head in "cs" or text.startswith("vCont;"):
            if head in "cs" and rest:
                return "E01"                            # going on from another address
            d.ask("run step" if head == "s" or text.startswith(("vCont;s", "vCont;S")) else "run")
            self.running = True
            return None
        if head in "zZ":
            kind, at, size = rest.split(",")[:3]
            low = int(at, 16)
            value = low if kind in "01" else ({"2": "w", "3": "r", "4": "a"}[kind], low, low + max(1, int(size, 16)))
            p.set_other(rest, value if head == "Z" else None)
            return "OK"
        if head == "D":
            return "detach"
        if head == "k":
            return "kill"
        return ""

    def _set(self, number: int, value: int) -> None:
        p = self.processor
        if number == 32 and value != p.pc():
            if value != (p.program.entry if p.program else 0) and value != 0:
                raise FpgaError("another address is not possible")
            p.reset(keep=True)                          # after `load`, and for `jump _start`
            return
        p.set_register(number, value)

    def _command(self, line: str) -> str:
        what, _, rest = line.strip().partition(" ")
        words = rest.split()
        d = self.debugger
        try:
            if what == "signals":
                return "".join(s["name"] + (f"[{s['first']}..{s['first'] + s['count'] - 1}]" if s["count"] else "") + f"  {s['bits']} bit\n"
                               for s in d.signals if rest.lower() in s["name"].lower()) or "no such signal\n"
            if what == "read" and words:
                return "".join(f"{n} = {v:#x} ({v})\n" for n, v in zip(words, d.read(*words)))
            if what == "write" and len(words) == 2:
                from .debug import number
                d.write(words[0], number(words[1]))
                return ""
            if what == "stop":
                if rest:
                    return f"stop {d.add_break(rest)}\n"
                return "".join(f"{b['id']}  {b['text']}\n" for b in d.breaks.values()) or "no stop conditions\n"
            if what == "unstop" and words:
                d.remove_break(int(words[0]))
                return ""
            if what == "clocks":
                status = d.clocks(int(words[0]) if words else 1)
                return f"clock {status['clock']}{'' if status['stopped'] else ', still running'}\n"
            if what == "reset":
                self.processor.reset()
                return "the FPGA starts anew\n"
        except (FpgaError, ValueError) as error:
            return f"{error}\n"
        return HELP


def debugger() -> str:
    """The GDB of this computer that knows RISC-V."""
    return next((name for name in ("gdb-multiarch", "riscv-none-elf-gdb", "riscv32-unknown-elf-gdb", "riscv64-unknown-elf-gdb") if shutil.which(name)), "gdb-multiarch")


def commands(program: str, port: int, gdb: str | None = None) -> str:
    """The GDB command line for the server. It works in the program's folder, where the compiler had the sources."""
    path = Path(program)
    return f'{gdb or debugger()} -cd "{path.parent}" "{path}" -ex "target remote :{port}"'


def vscode(program: str, port: int, gdb: str | None = None) -> dict[str, Any]:
    """An entry of .vscode/launch.json for the C/C++ extension."""
    return {"name": "Processor in the FPGA", "type": "cppdbg", "request": "launch", "program": program, "cwd": str(Path(program).parent),
            "MIMode": "gdb", "miDebuggerPath": gdb or debugger(), "miDebuggerServerAddress": f"localhost:{port}", "stopAtConnect": True,
            "setupCommands": [{"text": "set breakpoint auto-hw on"}]}
