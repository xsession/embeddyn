"""Firmware-domain adapter driving a real Renode emulation.

The adapter talks to Renode's External Control server (custom-cores branch of
https://github.com/xsession/renode, ``src/Renode/Network/ExternalControl``) and
advances virtual time with ``RunFor`` once per co-simulation activation.  The
firmware itself is unmodified: values enter through emulated peripherals (ADC
channels, GPIO inputs, memory-mapped registers) and leave through GPIO pins
(PWM duty measured from edge timestamps) or register reads.

Binding manifest (``options.bindings``)::

    adapter: renode
    machine: stm32            # default machine for all bindings
    bindings:
      - signal: firmware.pwm_duty
        endpoint: {object: sysbus.gpioPortA, property: gpio_duty, pin: 8, direction: output}
      - signal: firmware.measured_velocity
        endpoint: {object: sysbus.adc1, property: adc, channel: 0, scale: 100.0, direction: input}

Output properties: ``gpio_duty``, ``gpio_pulse_width``, ``gpio_state``, ``sysbus``,
``register_ratio``.
Input properties: ``adc``, ``gpio``, ``sysbus``, ``quadrature``.  See docs/reference/renode.md.

``quadrature`` drives an encoder's pins from its count (the signal, an integer): ``pins`` is a list of
``[object, pin]``, A and B (and Z) for ``mode: quadrature``, U, V and W for ``mode: hall``; ``index_every`` counts
between index pulses. The count's change since the last step becomes that many state changes of the pins, spread
evenly through the step (the step's ``RunFor`` is split), so the firmware sees every edge at its own time, however
fast the shaft turns. At most ``max_edges`` (default 256, and one a microsecond) go into one step; the rest carry
into the next (``encoder_backlog`` in the step's diagnostics).
``adc`` and ``gpio`` inputs are sent only when their value changes (the
peripheral keeps it); ``sysbus`` writes go out every step, because firmware
may overwrite RAM. An output binding with ``interval: <seconds>`` (not
``gpio_duty``/``gpio_pulse_width``) is read at most that often and holds its
value in between: for slow status registers in a fast co-simulation.

UARTs (``options.uarts``) are exposed by Renode as TCP socket terminals
(``CreateServerSocketTerminal`` + ``connector Connect``). After every step the
adapter drains what the firmware transmitted during that step and publishes
each complete line as an event on the UART's signal (topic). ``uart_write``
sends text to the firmware. That input crosses into the emulation
asynchronously, so it is a logged, non-deterministic boundary, unlike the
lock-step pin bindings::

    uarts:
      - {name: console, peripheral: sysbus.usart2, signal: mcu.console}   # port: 0 = pick a free one

Protocol (``options.api``): Renode >= 1.17 speaks the framed message protocol
(``renode_api_v2``); older builds, such as the original custom-cores fork, the
handshake protocol (``renode_api``). ``auto`` (default) reads ``renode --version``.

CAN (message protocol only): a ``CAN.CANExternalControlBus`` peripheral on the
machine's CAN hub carries frames to and from embeddyn::

    can:
      bus: extcan                     # the CANExternalControlBus peripheral
      signal: mcu.can                 # received frames -> events {id, data}
      fields:                         # decode received frames into signals
        - {signal: mcu.can_setpoint, id: 0x101, offset: 0, format: "<h", scale: 0.01}

With ``publish`` / ``subscribe`` the firmware joins a CAN bus shared with other
instances (``comms.can.CanBus`` and virtual boards): its frames go out on the
``publish`` topic (the bus model's input), and every frame other instances put on the
``subscribe`` topic (the wire) is written into the machine's CAN controller::

    can:
      bus: extcan
      signal: mcu.can
      publish: can.tx                 # frames the firmware sends -> the shared bus
      subscribe: can                  # frames on the bus -> the firmware
      name: mcu                       # sender name on the bus (default: the signal)

A chip with several controllers has the others in ``can_more``, a list of the same. ``attached`` puts CAN bridges and chips
on the machine's buses that its script does not have (:mod:`embeddyn.mechatronics.attach`).

``serial`` puts UARTs on lines shared with other boards, byte for byte in both directions; every byte arrives in the step after
the one it was sent in, spaced by the line's speed (:func:`embeddyn.mechatronics.attach.serial_lines`)::

    serial:
      - {port: usart1, publish: serial, subscribe: serial, name: mcu, baud: 115200}

``can_write(frame_id, data)`` sends a frame. Like UART input it is a logged
boundary input that takes effect at Renode's next sync point.

Frame faults (``dropout``, ``corrupt`` on a UART's or the CAN bus's signal,
see ``faults.py``) are applied here, to every UART byte and CAN frame in
both directions; the orchestrator hands them over with ``attach_faults``.

SPI sensors (message protocol only): devices modelled in Python
(``options.spi``, see ``spi_devices.py``) answer an
``SPI.ExternalControlSPIPeripheral`` byte by byte, with their inputs taken
from signals at the start of each step. Renode's own sensor models (I2C
temperature, IMU, ...) are fed through a sysbus bridge peripheral and a plain
``sysbus`` binding; see docs/reference/renode.md.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import signal
import socket
import struct
import subprocess
import tempfile
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping

from ...proctree import terminate_tree
from .base import SimulatorAdapter, StepResult
from .renode_api import GpioEvent, RenodeExternalControl
from ..spi_devices import SpiDevice, create_device
from .renode_api_v2 import CanFrame, RenodeMessageClient
from .renode_display import DisplayGrabber
from .renode_sound import MicrophoneFeed, SpeakerTap, attach_commands
from ..sound import Microphone, Track


@dataclass
class _Uart:
    name: str
    peripheral: str
    signal: str
    port: int
    sock: socket.socket | None = None
    buffer: bytes = b""
    rx_bytes: int = 0
    tx_bytes: int = 0


_VERSION_CACHE: dict[str, tuple[int, ...] | None] = {}


def renode_version(executable: str) -> tuple[int, ...] | None:
    """(major, minor, patch) from `renode --version`, or None if it can't be read."""
    if executable not in _VERSION_CACHE:
        import re
        try:
            text = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=120).stdout
            match = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
            _VERSION_CACHE[executable] = tuple(int(x) for x in match.groups()) if match else None
        except (OSError, subprocess.SubprocessError):
            _VERSION_CACHE[executable] = None
    return _VERSION_CACHE[executable]


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]

OUTPUT_PROPERTIES = {"gpio_duty", "gpio_pulse_width", "gpio_state", "sysbus", "register_ratio"}
INPUT_PROPERTIES = {"adc", "gpio", "sysbus", "quadrature"}
QUADRATURE = ((True, False), (True, True), (False, True), (False, False))          # count mod 4 -> (A, B): A leads B
HALL = ((True, False, True), (True, False, False), (True, True, False), (False, True, False), (False, True, True),
        (False, False, True))                                                     # count mod 6 -> (U, V, W)


def encoder_levels(mode: str, count: int, index_every: int = 0) -> tuple[bool, ...]:
    """The pin levels of an encoder at a count (the same as encoders.py's model)."""
    if mode == "hall":
        return HALL[count % 6]
    levels = QUADRATURE[count % 4]
    return (*levels, count % index_every == 0) if index_every else levels
DEFAULT_RENODE_ARGS = ("--disable-gui", "--console", "--plain")
# Monitor messages that mean the startup script failed and the server will never open.
STARTUP_ERROR_MARKERS = ("Errors during compilation", "There was an error executing command", "Could not find file", "Error E")

LM3S_PLATFORM = "platforms/boards/ti/ek-lm3s2965.repl"
LM3S_MARKERS = ("platforms/boards/ti/ek-lm3s2965", "platforms/cpus/ti/lm3s")
LM3S_MODEL_SOURCES = (
    "SAMD1x/SAMD1x_CounterCore.cs",
    "Video/DisplayFrame.cs",
    "Stellaris/Stellaris_SYSCTL.cs",
    "Stellaris/Stellaris_Flash.cs",
    "Stellaris/Stellaris_Misc.cs",
    "Stellaris/Stellaris_GPIO.cs",
    "Stellaris/Stellaris_CAN.cs",
    "Stellaris/Stellaris_I2C.cs",
    "Stellaris/Stellaris_SSI.cs",
    "Parts/SSD1329.cs",
    "Stellaris/Stellaris_GPTM.cs",
    "Stellaris/Stellaris_PWM.cs",
    "Stellaris/Stellaris_Watchdog.cs",
)


def _renode_overlay_root() -> Path:
    return Path(__file__).resolve().parents[3] / "externals" / "renode"


def _renode_install_root(executable: str) -> Path | None:
    name = executable if Path(executable).exists() else shutil.which(executable)
    if not name:
        return None
    path = Path(name).resolve()
    for parent in (path.parent, *path.parents):
        if (parent / "platforms" / "boards").is_dir():
            return parent
    return None


def _merge_csharp_sources(paths: list[Path]) -> str:
    """One compilation unit from small Renode model sources, with their compile-time dependencies resolved."""
    uses: list[str] = []
    bodies: list[str] = []
    for path in paths:
        body: list[str] = []
        in_namespace = False
        for line in path.read_text(encoding="utf-8").splitlines():
            if not in_namespace and line.startswith("using ") and line.rstrip().endswith(";"):
                if line not in uses:
                    uses.append(line)
                continue
            if line.startswith("namespace "):
                in_namespace = True
            body.append(line)
        bodies.append("\n".join(body))
    return "\n".join(uses) + "\n\n" + "\n\n".join(bodies)


def _lm3s_overlay_source(overlay: Path) -> Path:
    peripheral_root = overlay / "src/Infrastructure/src/Emulator/Peripherals/Peripherals"
    sources = [peripheral_root / name for name in LM3S_MODEL_SOURCES]
    missing = [str(path) for path in sources if not path.is_file()]
    if missing:
        raise FileNotFoundError("Renode overlay model sources are missing: " + ", ".join(missing))
    digest = hashlib.sha256()
    for path in sources:
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    folder = base / "embeddyn" / "renode-overlay"
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / f"lm3s-models-{digest.hexdigest()[:16]}.cs"
    if not output.exists():
        output.write_text(_merge_csharp_sources(sources), encoding="utf-8")
    return output


def _lm3s_overlay_prefix(script: Path, executable: str) -> str:
    """Renode monitor commands that make the fork's LM3S boards available on stock Renode 1.17+."""
    try:
        text = script.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    if not any(marker in text for marker in LM3S_MARKERS):
        return ""
    root = _renode_install_root(executable)
    if root is not None and (root / LM3S_PLATFORM).is_file():
        return ""
    version = renode_version(executable)
    if version is not None and version < (1, 17, 0):
        found = ".".join(str(part) for part in version)
        raise ValueError("the LM3S2965/LM3S2110 boards need Renode 1.17+ or embeddyn's Renode fork; "
                         f"this Renode is {found}. Set RENODE_BIN to a newer Renode.")
    overlay = _renode_overlay_root()
    if not (overlay / LM3S_PLATFORM).is_file():
        raise ValueError("the LM3S2965/LM3S2110 models are in externals/renode; fetch them with "
                         "`git submodule update --init externals/renode` or use embeddyn's Renode fork")
    models = _lm3s_overlay_source(overlay)
    for path in (overlay, models):
        if any(ch.isspace() or ch in ';"' for ch in str(path)):
            raise ValueError(f"Renode overlay path must not contain whitespace, ';' or quotes: {path}")
    return f"path add @{overlay.as_posix()}; include @{models.as_posix()}; "


def _on_bus(peripheral: str) -> str:
    return peripheral if peripheral.startswith("sysbus.") else f"sysbus.{peripheral}"


def _int(value: Any) -> int:
    return int(value, 0) if isinstance(value, str) else int(value)


def _parse_spi(spec: Mapping[str, Any]) -> dict[str, Any]:
    """Validate one `spi:` entry (and that its device can be built) before any Renode starts."""
    peripheral, device = str(spec.get("peripheral", "")), str(spec.get("device", ""))
    if not peripheral or any(ch.isspace() or ch in ';"' for ch in peripheral) or not device:
        raise ValueError(f"spi entries need 'peripheral' (an ExternalControlSPIPeripheral path) and 'device': {dict(spec)}")
    parameters = dict(spec.get("parameters") or {})
    probe = create_device(device, parameters)
    inputs = {}
    for field, source in dict(spec.get("inputs") or {}).items():
        source = {"signal": source} if isinstance(source, str) else dict(source)
        if field not in getattr(probe, "inputs", ()):
            raise ValueError(f"SPI device {device} has no input {field!r} (inputs: {', '.join(probe.inputs)})")
        inputs[str(field)] = {"signal": str(source["signal"]), "scale": float(source.get("scale", 1.0)),
                              "offset": float(source.get("offset", 0.0))}
    outputs = {str(field): str(signal) for field, signal in dict(spec.get("outputs") or {}).items()}
    unknown = set(outputs) - set(getattr(probe, "outputs", ()))
    if unknown:
        raise ValueError(f"SPI device {device} has no output {', '.join(sorted(unknown))} (outputs: {', '.join(probe.outputs)})")
    return {"peripheral": peripheral, "device": device, "parameters": parameters, "machine": spec.get("machine"),
            "inputs": inputs, "outputs": outputs}


def _stop_process_tree(process: subprocess.Popen, timeout: float = 10.0) -> None:
    """Terminate a launched Renode and everything it started, and wait until all of it is gone,
    so the next run can bind the same External Control port."""
    if os.name != "posix":
        if process.poll() is None:
            terminate_tree(process.pid, timeout)  # the dotnet host's children hold the ports
            process.wait(timeout=5)
        return
    group = process.pid                       # start_new_session: the group id is the leader's pid

    def signal_group(number: int) -> bool:
        try:
            os.killpg(group, number)
            return True
        except ProcessLookupError:
            return False                      # the whole group has exited
        except PermissionError:
            return True                       # a member is still there (zombie or other owner)

    signal_group(signal.SIGTERM)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        process.poll()                        # reap the leader so it does not linger as a zombie
        if not signal_group(0):
            return
        time.sleep(0.05)
    signal_group(signal.SIGKILL)
    process.wait(timeout=5)
    deadline = time.monotonic() + 5.0
    while signal_group(0) and time.monotonic() < deadline:
        time.sleep(0.05)


def _float32_bits(value: float) -> int:
    return struct.unpack("<I", struct.pack("<f", float(value)))[0]


@dataclass
class RenodeBinding:
    signal: str
    direction: str
    property: str
    peripheral: str
    machine: str
    options: dict[str, Any] = field(default_factory=dict)

    def opt(self, key: str, default: Any = None) -> Any:
        return self.options.get(key, default)


@dataclass
class _DutyTracker:
    state: bool = False
    last_us: int = 0
    high_us: int = 0

    def on_event(self, event: GpioEvent, window_start: int, window_end: int) -> None:
        stamp = min(max(event.timestamp_us, window_start), window_end)
        if self.state:
            self.high_us += max(0, stamp - self.last_us)
        self.last_us = max(self.last_us, stamp)
        self.state = event.state


@dataclass
class _PulseTracker:
    """Width of the last complete high pulse, held until the next one ends,
    which is what an RC-servo or ESC input decoder sees."""
    state: bool = False
    rise_us: int | None = None
    last_fall_us: int = 0
    width_us: float = 0.0
    pulses: int = 0

    def on_event(self, event: GpioEvent) -> None:
        if event.state and not self.state:
            self.rise_us = event.timestamp_us
        elif self.state and not event.state:
            if self.rise_us is not None:
                self.width_us = float(event.timestamp_us - self.rise_us)
                self.pulses += 1
            self.last_fall_us = event.timestamp_us
        self.state = event.state

    def value_us(self, now_us: int, timeout_us: float | None) -> float:
        if timeout_us is not None and now_us - self.last_fall_us > timeout_us:
            return 0.0      # signal lost
        return self.width_us


def load_renode_bindings(path: Path | str | None, default_machine: str | None,
                         inline: list[Mapping[str, Any]] | None = None) -> list[RenodeBinding]:
    """Load Renode bindings from a manifest file and/or inline option list."""
    import yaml

    raw_items: list[Mapping[str, Any]] = []
    manifest_machine = default_machine
    if path:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        manifest_machine = default_machine or raw.get("machine")
        manifest_adapter = str(raw.get("adapter", "renode"))
        for item in raw.get("bindings", []):
            endpoint = dict(item.get("endpoint") or {})
            if str(endpoint.get("adapter", manifest_adapter)) != "renode":
                continue
            raw_items.append({"signal": item["signal"], **endpoint,
                              "direction": endpoint.get("direction", item.get("direction", "input"))})
    raw_items.extend(dict(item) for item in inline or [])

    bindings: list[RenodeBinding] = []
    errors: list[str] = []
    reserved = {"signal", "direction", "property", "object", "machine", "adapter", "unit"}
    for item in raw_items:
        signal = str(item.get("signal", ""))
        direction = str(item.get("direction", "input"))
        prop = str(item.get("property", ""))
        peripheral = str(item.get("object", ""))
        machine = str(item.get("machine") or manifest_machine or "")
        options = {k: v for k, v in item.items() if k not in reserved}
        allowed = OUTPUT_PROPERTIES if direction == "output" else INPUT_PROPERTIES if direction == "input" else set()
        if not signal:
            errors.append("binding without signal name")
        elif not allowed:
            errors.append(f"{signal}: direction must be 'input' or 'output', got {direction!r}")
        elif prop not in allowed:
            errors.append(f"{signal}: unsupported {direction} property {prop!r} (allowed: {', '.join(sorted(allowed))})")
        elif not machine:
            errors.append(f"{signal}: no Renode machine name (set 'machine' in the manifest or simulator options)")
        elif prop in {"gpio_duty", "gpio_pulse_width", "gpio_state", "gpio"} and ("pin" not in options or not peripheral):
            errors.append(f"{signal}: {prop} requires 'object' (GPIO peripheral) and 'pin'")
        elif prop == "adc" and ("channel" not in options or not peripheral):
            errors.append(f"{signal}: adc requires 'object' (ADC peripheral) and 'channel'")
        elif prop == "quadrature" and (options.get("mode", "quadrature") not in ("quadrature", "hall")
                                       or not isinstance(options.get("pins"), list)
                                       or len(options["pins"]) != (3 if options.get("mode") == "hall" else 3 if options.get("index_every") else 2)):
            errors.append(f"{signal}: quadrature requires 'pins': [[object, pin], ...]: A and B (and Z with 'index_every') "
                          "for mode quadrature, U, V and W for mode hall")
        elif prop in {"sysbus", "register_ratio"} and "address" not in options:
            errors.append(f"{signal}: {prop} requires 'address'")
        elif prop == "register_ratio" and "denominator_address" not in options:
            errors.append(f"{signal}: register_ratio requires 'denominator_address'")
        else:
            bindings.append(RenodeBinding(signal, direction, prop, peripheral or "sysbus", machine, options))
    if errors:
        raise ValueError("invalid Renode bindings:\n  " + "\n  ".join(errors))
    return bindings


class RenodeAdapter(SimulatorAdapter):
    """Drive firmware running in Renode through the External Control API."""

    name = "renode"

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 21234,
        timeout: float = 10.0,
        machine: str | None = None,
        bindings: str | None = None,
        inline_bindings: list[dict[str, Any]] | None = None,
        launch: bool = False,
        script: str | None = None,
        firmware: str | None = None,
        variables: dict[str, Any] | None = None,
        executable: str | None = None,
        renode_args: list[str] | None = None,
        server_name: str = "embeddyn",
        startup_timeout: float = 120.0,
        log_path: str | None = None,
        uarts: list[dict[str, Any]] | None = None,
        api: str = "auto",
        can: dict[str, Any] | None = None,
        can_more: list[dict[str, Any]] | None = None,
        attached: list[dict[str, Any]] | None = None,
        serial: list[dict[str, Any]] | None = None,
        spi: list[dict[str, Any]] | None = None,
        displays: list[dict[str, Any]] | None = None,
        network: str | None = None,
        speakers: list[dict[str, Any]] | None = None,
        microphones: list[dict[str, Any]] | None = None,
        advance_immediately: bool = True,
        fpga_debug: dict[str, Any] | None = None,
    ) -> None:
        self.host, self.port, self.timeout = host, int(port), float(timeout)
        self.machine = machine
        self.bindings_path = bindings
        self.inline_bindings = inline_bindings or []
        self.launch = bool(launch)
        self.advance_immediately = bool(advance_immediately)
        self.script = script
        self.firmware = firmware
        self.variables = dict(variables or {})
        if executable is None:
            from ..devboards import renode_executable
            executable = renode_executable()
        self.executable = executable or "renode"
        self.renode_args = list(renode_args) if renode_args is not None else list(DEFAULT_RENODE_ARGS)
        self.server_name = server_name
        self.startup_timeout = float(startup_timeout)
        self.log_path = log_path
        self.client: RenodeExternalControl | None = None
        self.process: subprocess.Popen[bytes] | None = None
        self._log_handle = None
        self.bindings: list[RenodeBinding] = []
        self._origin_us = 0
        self._now_us = 0
        self._duty: dict[str, _DutyTracker] = {}
        self._pulses: dict[str, _PulseTracker] = {}
        self._window = (0, 0)
        self._sent: dict[tuple[str, str, int], Any] = {}         # adc/gpio inputs as last sent
        self._encoders: dict[str, list[int | None]] = {}          # quadrature bindings: [count sent, count wanted]
        self._held: dict[str, tuple[int, float]] = {}            # interval outputs: (read at us, value)
        if api not in {"auto", "legacy", "message"}:
            raise ValueError("api must be auto, legacy or message")
        self.api = api
        self.can = dict(can or {})
        self.cans = [c for c in (self.can, *(dict(more) for more in can_more or [])) if c]     # a chip with several controllers
        self._can_frames: list[list[CanFrame]] = [[] for _ in self.cans]
        self._can_last: list[dict[int, bytes]] = [{} for _ in self.cans]
        self.attached = [dict(item) for item in attached or []]                  # chips and CAN bridges besides the script's (attach.py)
        if self.attached and not launch:
            raise ValueError("`attached` parts are added while Renode starts: they need `launch: true`")
        self.serial = [dict(item) for item in serial or []]                      # UARTs on lines shared with other boards
        if self.serial and not launch:
            raise ValueError("`serial` lines are made while Renode starts: they need `launch: true`")
        self._attach_folder: tempfile.TemporaryDirectory | None = None
        self.fpga_debug = dict(fpga_debug or {})     # {design, report, peripheral, wait}: the board's FPGA has a debugger (fpga/attached.py)
        self.fpga: Any = None                        # ... which is this, while the run goes on
        self._faults: Any = None                     # a FaultInjector with frame faults, if any
        self.spi = [_parse_spi(spec) for spec in spi or []]
        self.displays = [DisplayGrabber.from_spec(dict(spec)) for spec in displays or []]
        self.speakers = [SpeakerTap.from_spec(dict(spec), index) for index, spec in enumerate(speakers or [])]
        self.microphones = [MicrophoneFeed.from_spec(dict(spec), index) for index, spec in enumerate(microphones or [])]
        self._sound_folder: tempfile.TemporaryDirectory | None = None
        self.meter: Any = None                       # counts the code that runs (embeddyn/local/codeheat.py)
        self._spi_devices: list[SpiDevice] = []
        # a multi-drop UART network (uartnet.py): every node in this Renode, the line's frames as events
        self.network = None
        if network:
            from ..uartnet import FrameAssembler, TapReader, load_spec
            self.network = load_spec(network)
            self.machine = self.machine or self.network.nodes[0].name
            self._net_reader: Any = None
            self._net_frames = FrameAssembler(self.network.protocol, self.network.char_seconds)
            self._net_pending: list[tuple[float, str, int]] = []
            self._tap_reader_class = TapReader
        self.uarts: list[_Uart] = []
        for spec in uarts or []:
            name, peripheral = str(spec["name"]), str(spec["peripheral"])
            if not name.isidentifier() or any(ch.isspace() or ch in ';"' for ch in peripheral):
                raise ValueError(f"invalid UART name/peripheral: {name!r} {peripheral!r}")
            port = int(spec.get("port") or 0) or (_free_port() if self.launch else 0)
            if not port:
                raise ValueError(f"UART {name}: give `port` when Renode is not launched by embeddyn")
            self.uarts.append(_Uart(name, peripheral, str(spec.get("signal") or f"uart.{name}"), port))

    # ------------------------------------------------------------------ lifecycle
    def measure_code(self, memory: bool = False) -> Any:
        """Before the start: count what every core executes, and with ``memory`` what it reads and writes. Returns the Meter, which keeps the counts after the run;
        None for a Renode that somebody else started."""
        if not self.launch:
            return None
        from ...local.codeheat import Meter
        # an image for a serial flash (ESP32) goes into the flash's model: Renode does not know it as the machine's program
        flash = bool(self.firmware) and Path(self.firmware).suffix.lower() == ".bin"
        self.meter = Meter(memory, Path(self.firmware).resolve().as_posix() if flash else "")
        return self.meter

    def prepare(self, context: Mapping[str, Any]) -> None:
        self.bindings = load_renode_bindings(self.bindings_path, self.machine, self.inline_bindings)
        for tap in self.speakers:                        # without a source: the pin its signal is bound to
            pin = next((b for b in self.bindings if b.signal == tap.signal and b.property.startswith("gpio_")), None)
            if not tap.source and pin is not None:
                tap.source, tap.machine = f"{_on_bus(pin.peripheral)} {_int(pin.opt('pin'))}", pin.machine
        for feed in self.microphones:                    # the same for an ADC channel, which the microphone takes over
            channel = next((b for b in self.bindings if b.signal == feed.signal and b.property == "adc"), None)
            if channel is None:
                continue
            if not feed.target:
                feed.target, feed.machine = f"{_on_bus(channel.peripheral)} {_int(channel.opt('channel'))}", channel.machine
            self.bindings = [b for b in self.bindings if b is not channel]

    def launch_command(self) -> list[str]:
        if self.network is not None:
            from ..uartnet import write_script
            firmware = Path(self.firmware) if self.firmware else None
            self.script = str(write_script(self.network, tag="lab", firmware=firmware))
            self.firmware = None                     # the network script loads it into every node
            tap = Path(self.script).with_suffix(".tap")
            tap.unlink(missing_ok=True)
            self._net_reader = self._tap_reader_class(tap)
        if not self.script:
            raise ValueError("Renode launch requires 'script' (a .resc that loads the machine and firmware)")
        script = Path(self.script).resolve()
        paths = [script] + ([Path(self.firmware).resolve()] if self.firmware else [])
        for path in paths:
            if any(ch.isspace() or ch in ';"' for ch in str(path)):
                raise ValueError(f"Renode path must not contain whitespace, ';' or quotes: {path}")
        prefix = f"$bin=@{paths[1]}; " if self.firmware else ""
        for key, value in self.variables.items():
            if not str(key).isidentifier() or any(ch in str(value) for ch in ';"\n'):
                raise ValueError(f"invalid Renode variable {key!r}={value!r}")
            prefix += f'${key}="{value}"; '
        sound = ""
        if self.speakers or self.microphones:
            self._sound_folder = tempfile.TemporaryDirectory(prefix="embeddyn-sound-")
            sound = attach_commands(self.speakers, self.microphones, Path(self._sound_folder.name), self.machine or "") + "; "
        added = ""
        if self.attached or self.serial:
            from .. import attach
            self._attach_folder = tempfile.TemporaryDirectory(prefix="embeddyn-attached-")
            if self.attached:
                added = attach.commands(self.attached, script, self.machine, Path(self._attach_folder.name)) + "; "
            if self.serial:
                added += attach.serial_commands(self.serial, script, self.machine, Path(self._attach_folder.name)) + "; "
        if self.fpga_debug:
            from ..fpga import RUNTIME
            self.fpga_debug["port"] = _free_port()
            added += (f"include @{RUNTIME / 'FpgaDebug.cs'}; {self.fpga_debug['peripheral']} StartFpgaDebug {self.fpga_debug['port']} "
                      f"{'true' if self.fpga_debug.get('wait', True) else 'false'}; ")
        # embeddyn paces the run; Renode must not wait for the wall clock on top
        pace = "emulation SetGlobalAdvanceImmediately true; " if self.advance_immediately else ""
        overlay = _lm3s_overlay_prefix(script, self.executable)
        monitor = f'{overlay}{prefix}include @{script}; {added}{sound}{pace}'
        for uart in self.uarts:
            monitor += (f'emulation CreateServerSocketTerminal {uart.port} "{uart.name}" false'
                        f'; connector Connect {uart.peripheral} {uart.name}; ')
        if self.meter is not None:
            monitor += self.meter.commands() + "; "
        # last: once it answers, everything else is there to connect to
        monitor += f'emulation CreateExternalControlServer "{self.server_name}" {self.port}'
        return [self.executable, *self.renode_args, "-e", monitor]

    def start(self, initial_signals: Mapping[str, float]) -> None:
        if not self.bindings:
            self.prepare({})
        try:
            self._start(initial_signals)
        except BaseException:
            self.stop()  # the manager only stops adapters whose start() succeeded
            raise

    def _start(self, initial_signals: Mapping[str, float]) -> None:
        if self.launch:
            self._launch()
        self.client = self._connect()
        if self.fpga_debug:
            from ..fpga.attached import Attached
            from ..fpga.debug import Remote
            self.fpga = Attached(Remote(self.fpga_debug["port"], self.timeout), self.fpga_debug["design"], self.fpga_debug.get("report"))
        self._origin_us = self._now_us = self.client.get_time_us()
        self._sent.clear()
        self._held.clear()
        self._duty.clear()
        self._pulses.clear()
        for binding in self.bindings:
            if binding.property == "gpio_duty":
                pin = _int(binding.opt("pin"))
                tracker = _DutyTracker(state=self.client.gpio_get(binding.machine, binding.peripheral, pin),
                                       last_us=self._now_us)
                self._duty[binding.signal] = tracker
                self.client.gpio_subscribe(binding.machine, binding.peripheral, pin,
                                           lambda event, t=tracker: t.on_event(event, *self._window))
            elif binding.property == "gpio_pulse_width":
                pin = _int(binding.opt("pin"))
                pulse = _PulseTracker(state=self.client.gpio_get(binding.machine, binding.peripheral, pin),
                                      last_fall_us=self._now_us)
                self._pulses[binding.signal] = pulse
                self.client.gpio_subscribe(binding.machine, binding.peripheral, pin, pulse.on_event)
        for uart in self.uarts:
            uart.sock = socket.create_connection((self.host, uart.port), timeout=self.timeout)
            uart.sock.setblocking(False)
        for frames, last in zip(self._can_frames, self._can_last):
            frames.clear()
            last.clear()
        if self.cans:
            if not isinstance(self.client, RenodeMessageClient):
                raise RuntimeError("CAN bindings need Renode >= 1.17 (External Control message protocol)")
            for index, can in enumerate(self.cans):
                self.client.can_subscribe(self.machine or "", str(can["bus"]), lambda frame, at=index: self._on_can_frame(frame, at))
        self._spi_devices = []
        if self.spi and not isinstance(self.client, RenodeMessageClient):
            raise RuntimeError("SPI devices need Renode >= 1.17 (External Control message protocol)")
        for spec in self.spi:          # a fresh device per run, so every run starts from power-up
            device = create_device(spec["device"], spec["parameters"])
            self._spi_devices.append(device)
            self.client.spi_register(spec["machine"] or self.machine or "", spec["peripheral"],
                                     device.transmit, device.finish)
        for device in (*self.speakers, *self.microphones):
            device.connect(self._reader(device))
        self._apply_inputs(initial_signals)

    def _reader(self, device: SpeakerTap | MicrophoneFeed):
        machine = device.machine or self.machine or ""
        return lambda address: self.client.bus_read(machine, address, 4)

    def attach_faults(self, injector: Any) -> None:
        """Frame faults for the UARTs' and the CAN bus's signals (called by the orchestrator)."""
        self._faults = injector

    def _seconds(self, time_us: int) -> float:
        return (time_us - self._origin_us) / 1_000_000

    def _fault_bytes(self, signal: str, data: bytes, time_seconds: float, direction: str) -> bytes:
        """UART traffic through the frame faults: every byte is a frame."""
        if self._faults is None or signal not in self._faults.frames_by_signal:
            return data
        out = bytearray()
        for byte in data:
            kept = self._faults.frame(signal, bytes([byte]), time_seconds, direction=direction)
            if kept is not None:
                out += kept
        return bytes(out)

    def _drain_uarts(self, now_seconds: float) -> list[dict[str, Any]]:
        """Bytes the firmware sent during the step, as one event per complete line."""
        events = []
        for uart in self.uarts:
            if uart.sock is None:
                continue
            while True:
                try:
                    chunk = uart.sock.recv(65536)
                except (BlockingIOError, InterruptedError):
                    break
                if not chunk:
                    break
                uart.rx_bytes += len(chunk)
                uart.buffer += self._fault_bytes(uart.signal, chunk, now_seconds, "output")
            *lines, uart.buffer = uart.buffer.split(b"\n")
            for line in lines:
                text = line.rstrip(b"\r").decode("utf-8", errors="replace")
                events.append({"time_seconds": now_seconds, "topic": uart.signal, "payload": text})
        return events

    def uart_write(self, name_or_signal: str, text: str) -> int:
        """Send text to a UART (by name or signal). Asynchronous: lands at Renode's next sync point."""
        for uart in self.uarts:
            if name_or_signal in (uart.name, uart.signal) and uart.sock is not None:
                data = self._fault_bytes(uart.signal, text.encode("utf-8"), self._seconds(self._now_us), "input")
                uart.sock.setblocking(True)
                try:
                    uart.sock.sendall(data)
                finally:
                    uart.sock.setblocking(False)
                uart.tx_bytes += len(data)
                return len(data)
        raise KeyError(f"no connected UART {name_or_signal!r}")

    def step(self, time_seconds: float, step_seconds: float, inputs: Mapping[str, float]) -> StepResult:
        if self.client is None:
            raise RuntimeError("Renode adapter is not started")
        # The scheduler passes the activation's target (end) time. Integer-microsecond
        # targets derived from absolute co-simulation time avoid float drift.
        target_us = self._origin_us + round(time_seconds * 1_000_000)
        interval = target_us - self._now_us
        if interval < 0:
            raise RuntimeError(f"Renode is ahead of the co-simulation ({self._now_us} us > {target_us} us)")
        self._apply_inputs(inputs)
        start_us = self._now_us
        for tracker in self._duty.values():
            tracker.high_us, tracker.last_us = 0, start_us
        self._window = (start_us, target_us)
        backlog = 0
        levels = {}
        for feed in self.microphones:
            machine = feed.machine or self.machine or ""
            levels[feed.signal] = feed.supply((target_us - self._origin_us) / 1_000_000,
                                              lambda address, value: self.client.bus_write(machine, address, value),
                                              lambda address, data: self.client.bus_write_bytes(machine, address, data))
        if interval and self._encoders:
            backlog = self._run_with_edges(interval)
        elif interval:
            self.client.run_for(interval)
        self._now_us = target_us
        outputs = self._read_outputs(start_us, target_us)
        for tap in self.speakers:
            machine = tap.machine or self.machine or ""
            levels[tap.signal] = tap.collect(self._reader(tap),
                                             lambda address, count: self.client.bus_read_bytes(machine, address, count))
        outputs.update({signal: level for signal, level in levels.items() if signal not in outputs})
        diagnostics: dict[str, Any] = {"renode_time_us": target_us, "run_for_us": interval}
        if backlog:
            diagnostics["encoder_backlog"] = backlog
        if self.uarts:
            diagnostics["events"] = self._drain_uarts((target_us - self._origin_us) / 1_000_000)
        if self.serial:
            diagnostics.setdefault("events", []).extend(self._serial_events(start_us, target_us))
        if self.network is not None:
            diagnostics.setdefault("events", []).extend(self._network_events(target_us))
        for spec, device in zip(self.spi, self._spi_devices):
            values = device.output_values()
            outputs.update({signal: values[field] for field, signal in spec["outputs"].items()})
        if self.cans:
            outputs.update(self._can_outputs())
            diagnostics.setdefault("events", []).extend(self._can_events())
        now_seconds = (target_us - self._origin_us) / 1_000_000
        for display in self.displays:
            if display.due(now_seconds):
                event = display.grab(now_seconds, self._bus_word, self._bus_bytes)
                if event:
                    diagnostics.setdefault("events", []).append(event)
        return StepResult(outputs, diagnostics)

    def _serial_events(self, start_us: int, target_us: int) -> list[dict[str, Any]]:
        """What the ports on serial lines sent in this step: one event for bytes that follow each other closely."""
        from ..attach import BAUD, SERIAL_BASE, SERIAL_SIZE
        events, machine = [], self.machine or ""
        for index, line in enumerate(self.serial):
            base, sent = SERIAL_BASE + index * SERIAL_SIZE, []
            while count := min(256, self.client.bus_read(machine, base, 4)):
                block = self.client.bus_read_bytes(machine, base + 0x800, 8 * count)
                sent += [(int.from_bytes(block[k:k + 4], "little"), block[k + 4]) for k in range(0, len(block), 8)]
                self.client.bus_write(machine, base, count)
            if not line.get("publish"):
                continue
            baud = int(line.get("baud") or BAUD)
            gap, bursts = max(500, 30_000_000 // baud), []
            for low, byte in sent:                       # the time is a 32-bit count of microseconds: near this step's end
                t = min(max(target_us - ((target_us - low) & 0xFFFFFFFF), start_us), target_us)
                if bursts and t - bursts[-1][1] <= gap:
                    bursts[-1][1] = t
                    bursts[-1][2].append(byte)
                else:
                    bursts.append([t, t, bytearray([byte])])
            sender = str(line.get("name") or self.name)
            events += [{"time_seconds": self._seconds(t), "topic": str(line["publish"]),
                        "payload": {"proto": "uart", "data": bytes(data).hex(), "src": sender, "baud": baud}} for t, _, data in bursts]
        return events

    def _receive_serial(self, event: Any) -> None:
        """Bytes of another board (or a virtual device) on a serial line, into the RX of the ports that listen to it."""
        from ..attach import SERIAL_BASE, SERIAL_SIZE
        frame = event.payload
        for index, line in enumerate(self.serial):
            if event.topic not in self._topics_of(line) or frame.get("src") == str(line.get("name") or self.name):
                continue
            try:
                data = bytes.fromhex(str(frame.get("data", "")))
            except ValueError:
                continue
            for at in range(0, len(data), 0x400):
                self.client.bus_write_bytes(self.machine or "", SERIAL_BASE + index * SERIAL_SIZE + 0x400, data[at:at + 0x400])

    def _network_events(self, target_us: int) -> list[dict[str, Any]]:
        """Frames on the network's line up to this step's end, as analyzer events (UART, src/peer: nodes)."""
        from ..uartnet import frame_event
        if self._net_reader is None:
            return []
        self._net_pending += self._net_reader.read()
        limit = target_us / 1e6
        due = [item for item in self._net_pending if item[0] <= limit]
        self._net_pending = [item for item in self._net_pending if item[0] > limit]
        frames = self._net_frames.feed(due) + self._net_frames.flush(limit)
        return [frame_event(self.network, frame, self._origin_us / 1e6) for frame in frames]

    def _bus_word(self, address: int) -> int:
        return self.client.bus_read(self.machine or "", address, 4)

    def _bus_bytes(self, address: int, count: int) -> bytes:
        return self.client.bus_read_bytes(self.machine or "", address, count)

    def read_memory(self, address: int, size: int) -> int:
        """An unsigned number of 1, 2 or 4 bytes, read from the bus between two steps."""
        if self.client is None:
            raise RuntimeError("Renode adapter is not started")
        return self.client.bus_read(self.machine or "", address, size)

    def display_png(self, name_or_signal: str) -> bytes | None:
        """The latest frame of a display binding (by name or signal) as PNG, or None before the first frame."""
        for display in self.displays:
            if name_or_signal in (display.name, display.signal):
                return display.png()
        raise KeyError(f"no display {name_or_signal!r}")

    def audio_track(self, name_or_signal: str) -> Track:
        """What a speaker (by name or signal) has played so far."""
        for tap in self.speakers:
            if name_or_signal in (tap.name, tap.signal):
                return tap.track
        raise KeyError(f"no speaker {name_or_signal!r}")

    def microphone(self, name_or_signal: str) -> Microphone:
        """The source a microphone (by name or signal) hears."""
        for feed in self.microphones:
            if name_or_signal in (feed.name, feed.signal):
                return feed.source
        raise KeyError(f"no microphone {name_or_signal!r}")

    def _can_events(self) -> list[dict[str, Any]]:
        """Frames the firmware sent this step: on its signal topic, or on the shared bus's input topic."""
        events = []
        for can, frames in zip(self.cans, self._can_frames):
            topic = str(can.get("publish") or can.get("signal", "can"))
            sender = str(can.get("name") or can.get("signal", "can"))
            for frame in frames:
                payload: dict[str, Any] = {"id": frame.frame_id, "data": frame.data.hex()}
                if can.get("publish"):
                    payload.update(proto="can", src=sender)
                    if frame.frame_id > 0x7FF:
                        payload["ext"] = True
                events.append({"time_seconds": frame.time_ns / 1e9 - self._origin_us / 1e6, "topic": topic, "payload": payload})
            frames.clear()
        return events

    @staticmethod
    def _topics_of(bus: dict[str, Any]) -> set[str]:
        topics = bus.get("subscribe")
        return {str(t) for t in (topics if isinstance(topics, list) else [topics]) if t}

    @property
    def subscribed_topics(self) -> set[str]:
        return set().union(*(self._topics_of(bus) for bus in (*self.cans, *self.serial)))

    def receive_events(self, events: list[Any]) -> None:
        """What other instances put on the shared buses: into the machine's CAN controllers and serial ports."""
        for event in events:
            frame = event.payload
            if isinstance(frame, dict) and frame.get("proto") == "uart":
                self._receive_serial(event)
                continue
            if not isinstance(frame, dict) or "id" not in frame or frame.get("rtr"):
                continue
            for index, can in enumerate(self.cans):
                topics = self._topics_of(can)
                if frame.get("src") == str(can.get("name") or can.get("signal", "can")) or (len(self.cans) > 1 and event.topic not in topics):
                    continue
                try:
                    self.can_write(int(frame["id"]), bytes.fromhex(str(frame.get("data", ""))), index)
                except (KeyError, ValueError):
                    continue

    def stop(self) -> None:
        for tap in self.speakers:
            if tap.wav and len(tap.track):
                Path(tap.wav).parent.mkdir(parents=True, exist_ok=True)
                Path(tap.wav).write_bytes(tap.track.wav())
        for uart in self.uarts:
            if uart.sock is not None:
                uart.sock.close()
                uart.sock = None
        if self.fpga is not None:
            self.fpga.close()
            self.fpga = None
        if self.meter is not None and self.process is not None and self.process.poll() is None:
            self.meter.ask("flush")                  # the counts of the last moments
        if self.client is not None:
            self.client.close()
            self.client = None
        if self.process is not None:
            _stop_process_tree(self.process)
            self.process = None
        if self._log_handle is not None:
            self._log_handle.close()
            self._log_handle = None
        if self._sound_folder is not None:
            self._sound_folder.cleanup()
            self._sound_folder = None
        if self._attach_folder is not None:
            self._attach_folder.cleanup()
            self._attach_folder = None

    def capabilities(self) -> dict[str, bool]:
        return {"deterministic_step": True, "variable_step": True, "checkpoint": False,
                "real_time": False, "events": True, "buses": bool(self.uarts) or self.network is not None,
                "firmware_in_the_loop": True}

    def health(self) -> dict[str, object]:
        return {
            "name": self.name,
            "executable": shutil.which(self.executable) or self.executable,
            "endpoint": f"{self.host}:{self.port}",
            "launch": self.launch,
            "script": self.script,
            "firmware": self.firmware,
            "connected": self.client is not None,
            "process_running": self.process is not None and self.process.poll() is None,
            "bindings": len(self.bindings),
        }

    # ------------------------------------------------------------------ helpers
    def _launch(self) -> None:
        command = self.launch_command()
        if not self.log_path:
            # Always capture output so startup failures can be reported.
            handle, self.log_path = tempfile.mkstemp(prefix="embeddyn-renode-", suffix=".log")
            os.close(handle)
        Path(self.log_path).parent.mkdir(parents=True, exist_ok=True)
        self._log_handle = open(self.log_path, "wb")
        # stdin stays open: with --console Renode would quit on EOF.
        # Own process group: the `renode` launcher script runs dotnet as a child (no exec), so
        # stopping only the script would leave Renode alive and still listening on the port.
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=self._log_handle,
                                        stderr=subprocess.STDOUT, start_new_session=os.name == "posix")

    def _startup_error(self) -> str | None:
        """Return the first Monitor error Renode logged while running the script."""
        if not self.log_path or not Path(self.log_path).exists():
            return None
        text = Path(self.log_path).read_text(encoding="utf-8", errors="replace")
        for marker in STARTUP_ERROR_MARKERS:
            index = text.find(marker)
            if index >= 0:
                lines = text[index:].splitlines()
                return " | ".join(line.strip() for line in lines[:2] if line.strip())
        return None

    def _connect(self) -> RenodeExternalControl:
        deadline = time.monotonic() + (self.startup_timeout if self.launch else self.timeout)
        last_error: Exception | None = None
        while time.monotonic() < deadline:
            if self.process is not None:
                if self.process.poll() is not None:
                    raise RuntimeError(f"Renode exited with code {self.process.returncode} before accepting "
                                       f"connections (see {self.log_path})")
                error = self._startup_error()
                if error:
                    raise RuntimeError(f"Renode script failed: {error} (see {self.log_path})")
            try:
                if self.protocol() == "message":
                    return RenodeMessageClient.connect(self.host, self.port, timeout=self.timeout)
                return RenodeExternalControl.connect(self.host, self.port, timeout=self.timeout)
            except (ConnectionRefusedError, socket.timeout, OSError) as exc:
                last_error = exc
                time.sleep(0.2)
        raise RuntimeError(f"cannot reach Renode External Control server at {self.host}:{self.port}: {last_error}"
                           + (f" (see {self.log_path})" if self.log_path else ""))

    def _apply_inputs(self, inputs: Mapping[str, Any]) -> None:
        assert self.client is not None
        self._apply_spi_inputs(inputs)
        for binding in self.bindings:
            if binding.direction != "input" or binding.signal not in inputs:
                continue
            raw = float(inputs[binding.signal]) * float(binding.opt("scale", 1.0)) + float(binding.opt("offset", 0.0))
            if binding.property == "adc":
                raw = min(max(raw, float(binding.opt("min", 0))), float(binding.opt("max", 0xFFFFFFFF)))
                vref = binding.opt("counts_vref")
                if vref is not None and isinstance(self.client, RenodeMessageClient):
                    # The binding is in conversion counts (patched pre-1.17 STM32_ADC); Renode >= 1.17
                    # ADCs take microvolts, so convert with the ADC's reference and full scale.
                    raw = raw / float(binding.opt("counts_full_scale", 4095)) * float(vref) * 1e6
                channel = _int(binding.opt("channel"))
                key, value = (f"{binding.machine}:{binding.peripheral}", "adc", channel), round(raw)
                if self._sent.get(key) != value:
                    self.client.adc_set(binding.machine, binding.peripheral, channel, value)
                    self._sent[key] = value
            elif binding.property == "gpio":
                level = raw >= float(binding.opt("threshold", 0.5))
                if binding.opt("invert", False):
                    level = not level
                pin = _int(binding.opt("pin"))
                key = (f"{binding.machine}:{binding.peripheral}", "gpio", pin)
                if self._sent.get(key) != level:
                    self.client.gpio_set(binding.machine, binding.peripheral, pin, level)
                    self._sent[key] = level
            elif binding.property == "quadrature":
                state = self._encoders.setdefault(binding.signal, [None, 0])
                state[1] = round(raw)
                if state[0] is None:                  # the first value: the pins as they are there, no edges
                    state[0] = state[1]
                    self._set_encoder_pins(binding, state[0])
            elif binding.property == "sysbus":
                value = _float32_bits(raw) if binding.opt("float32", False) else round(raw)
                width = 4 if binding.opt("float32", False) else int(binding.opt("width", 4))
                self.client.bus_write(binding.machine, _int(binding.opt("address")), value,
                                      width=width, context=binding.peripheral)

    def _encoder_binding(self, signal: str) -> RenodeBinding:
        return next(b for b in self.bindings if b.property == "quadrature" and b.signal == signal)

    def _set_encoder_pins(self, binding: RenodeBinding, count: int, only_changed: bool = False) -> None:
        assert self.client is not None
        levels = encoder_levels(str(binding.opt("mode", "quadrature")), count, int(binding.opt("index_every", 0) or 0))
        for (obj, pin), level in zip(binding.opt("pins"), levels):
            if binding.opt("invert", False):
                level = not level
            key = (f"{binding.machine}:{obj}", "gpio", int(pin))
            if only_changed and self._sent.get(key) == level:
                continue
            self.client.gpio_set(binding.machine, str(obj), int(pin), level)
            self._sent[key] = level

    def _run_with_edges(self, interval: int) -> int:
        """Run ``interval`` µs with the encoders' pending counts as pin changes spread through it; returns the
        counts left for the next step."""
        assert self.client is not None
        events: list[tuple[int, str, int]] = []
        left = 0
        for signal, state in self._encoders.items():
            sent, wanted = state
            if sent is None or sent == wanted:
                continue
            binding = self._encoder_binding(signal)
            limit = max(1, min(int(binding.opt("max_edges", 256)), interval - 1 if interval > 1 else 1))
            steps = wanted - sent
            n = min(abs(steps), limit)
            left += abs(steps) - n
            direction = 1 if steps > 0 else -1
            for i in range(1, n + 1):
                events.append((round(interval * i / (n + 1)), signal, sent + direction * i))
            state[0] = sent + direction * n
        done = 0
        for at, signal, count in sorted(events):
            if at > done:
                self.client.run_for(at - done)
                done = at
            self._set_encoder_pins(self._encoder_binding(signal), count, only_changed=True)
        if interval > done:
            self.client.run_for(interval - done)
        return left

    def _apply_spi_inputs(self, inputs: Mapping[str, Any]) -> None:
        for spec, device in zip(self.spi, self._spi_devices):
            values = {}
            for field, source in spec["inputs"].items():
                if source["signal"] in inputs:
                    values[field] = float(inputs[source["signal"]]) * source["scale"] + source["offset"]
            if values:
                device.set_inputs(values)

    def protocol(self) -> str:
        if self.api != "auto":
            return self.api
        version = renode_version(self.executable) if self.launch else None
        return "message" if version and version >= (1, 17, 0) else "legacy"

    def _on_can_frame(self, frame: CanFrame, index: int = 0) -> None:
        signal = str(self.cans[index].get("signal", "can"))
        if self._faults is not None and signal in self._faults.frames_by_signal:
            data = self._faults.frame(signal, frame.data, frame.time_ns / 1e9 - self._origin_us / 1e6,
                                      direction="output", frame_id=frame.frame_id)
            if data is None:
                return                                 # lost: neither an event nor decoded
            frame = replace(frame, data=data)
        self._can_frames[index].append(frame)
        self._can_last[index][frame.frame_id] = frame.data

    def _can_outputs(self) -> dict[str, float]:
        outputs = {}
        for field_spec, last in ((spec, last) for can, last in zip(self.cans, self._can_last) for spec in can.get("fields", [])):
            data = last.get(int(field_spec["id"]))
            if data is None:
                continue
            fmt = str(field_spec.get("format", "<h"))
            offset = int(field_spec.get("offset", 0))
            if offset + struct.calcsize(fmt) > len(data):
                continue
            (raw,) = struct.unpack_from(fmt, data, offset)
            outputs[str(field_spec["signal"])] = float(raw) * float(field_spec.get("scale", 1.0)) + float(field_spec.get("offset_value", 0.0))
        return outputs

    def can_write(self, frame_id: int, data: bytes, index: int = 0) -> bool:
        """Send a CAN frame from the host (asynchronous boundary input). False if a fault lost it."""
        if not self.cans or not isinstance(self.client, RenodeMessageClient):
            raise KeyError("CAN needs `can:` options and Renode >= 1.17 (message protocol)")
        can = self.cans[index]
        signal = str(can.get("signal", "can"))
        data = bytes(data)
        if self._faults is not None and signal in self._faults.frames_by_signal:
            faulted = self._faults.frame(signal, data, self._seconds(self._now_us), direction="input",
                                         frame_id=int(frame_id))
            if faulted is None:
                return False
            data = faulted
        self.client.can_send(self.machine or "", str(can["bus"]), int(frame_id), data)
        return True

    def _read_outputs(self, start_us: int, end_us: int) -> dict[str, float]:
        assert self.client is not None
        outputs: dict[str, float] = {}
        for binding in self.bindings:
            if binding.direction != "output":
                continue
            scale, offset = float(binding.opt("scale", 1.0)), float(binding.opt("offset", 0.0))
            interval = binding.opt("interval")
            if interval is not None and binding.property not in ("gpio_duty", "gpio_pulse_width"):
                held = self._held.get(binding.signal)
                if held is not None and end_us - held[0] < float(interval) * 1e6 - 0.5:
                    outputs[binding.signal] = held[1]
                    continue
            if binding.property == "gpio_duty":
                tracker = self._duty[binding.signal]
                if tracker.state:
                    tracker.high_us += max(0, end_us - tracker.last_us)
                tracker.last_us = end_us
                span = end_us - start_us
                value = (tracker.high_us / span) if span else float(tracker.state)
                if binding.opt("invert", False):
                    value = 1.0 - value
            elif binding.property == "gpio_pulse_width":
                # seconds (scale 1e6 for microseconds); `timeout` seconds without a pulse -> 0
                timeout = binding.opt("timeout")
                value = self._pulses[binding.signal].value_us(
                    end_us, None if timeout is None else float(timeout) * 1e6) * 1e-6
            elif binding.property == "gpio_state":
                value = float(self.client.gpio_get(binding.machine, binding.peripheral, _int(binding.opt("pin"))))
                if binding.opt("invert", False):
                    value = 1.0 - value
            elif binding.property == "sysbus" and binding.opt("float32", False):
                bits = self.client.bus_read(binding.machine, _int(binding.opt("address")), width=4,
                                            context=binding.peripheral)
                value = struct.unpack("<f", struct.pack("<I", bits))[0]
            elif binding.property == "sysbus":
                width = int(binding.opt("width", 4))
                value = float(self._read_register(binding, binding.opt("address"), width))
            else:  # register_ratio, e.g. timer CCR / (ARR + 1) -> PWM duty
                width = int(binding.opt("width", 4))
                numerator = self._read_register(binding, binding.opt("address"), width)
                denominator = self._read_register(binding, binding.opt("denominator_address"), width)
                denominator += float(binding.opt("denominator_offset", 0))
                value = numerator / denominator if denominator else 0.0
            outputs[binding.signal] = value * scale + offset
            if interval is not None:
                self._held[binding.signal] = (end_us, outputs[binding.signal])
        return outputs

    def _read_register(self, binding: RenodeBinding, address: Any, width: int) -> int:
        assert self.client is not None
        value = self.client.bus_read(binding.machine, _int(address), width=width, context=binding.peripheral)
        mask = int(binding.opt("mask", 0))
        if mask:
            value &= mask
        if binding.opt("signed", False) and value & (1 << (8 * width - 1)):
            value -= 1 << (8 * width)
        return value


# Backwards-compatible name used by earlier factory/tests.
RenodeSocketAdapter = RenodeAdapter
