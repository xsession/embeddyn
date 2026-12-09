"""End-to-end test application for the CANUSB-compatible Renode backend.

The default test protocol matches embeddyn's ``rc-servo-l476`` firmware:
status frames on CAN ID 0x101 and a fault-clear command on CAN ID 0x200.
It intentionally connects through ``bustype='canusb'`` so the normal GUI
connection path is exercised, including the transparent Renode redirection.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

# Allow running this file directly as:
#   python mediso_packages/cantools/renode_can/test_app.py
_MEDISO_PACKAGES = Path(__file__).resolve().parents[2]
if str(_MEDISO_PACKAGES) not in sys.path:
    sys.path.insert(0, str(_MEDISO_PACKAGES))

from cantools.can_network import Network  # noqa: E402
from cantools.renode_can import ENDPOINT_ENV, parse_endpoint  # noqa: E402

STATUS_ID = 0x101
COMMAND_ID = 0x200


def can_id(value: str) -> int:
    return int(value, 0)


def s16(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset:offset + 2], "little", signed=True)


def decode_servo_status(data: bytes) -> dict[str, float | int]:
    if len(data) < 8:
        return {"raw": data.hex()}
    trim_raw = int.from_bytes(data[6:7], "little", signed=True)
    return {
        "setpoint_deg": s16(data, 0) / 100.0,
        "feedback_deg": s16(data, 2) / 100.0,
        "pulse_us": int.from_bytes(data[4:6], "little"),
        "trim_deg": trim_raw / 10.0,
        "fault": data[7],
    }


def format_status(frame: dict[str, float | int]) -> str:
    if "raw" in frame:
        return f"raw={frame['raw']}"
    return (
        f"setpoint={frame['setpoint_deg']:+.2f} deg  "
        f"feedback={frame['feedback_deg']:+.2f} deg  "
        f"pulse={frame['pulse_us']:4d} us  "
        f"trim={frame['trim_deg']:+.1f} deg  "
        f"fault={frame['fault']}"
    )


def start_renode(args: argparse.Namespace) -> subprocess.Popen | None:
    if not args.start_renode:
        return None

    renode_exe = args.renode_exe or os.environ.get("RENODE_EXE")
    resc = args.resc or os.environ.get("RENODE_RESC")
    if not renode_exe:
        raise RuntimeError("--start-renode requires --renode-exe or RENODE_EXE")
    if not resc:
        raise RuntimeError("--start-renode requires --resc or RENODE_RESC")

    endpoint = parse_endpoint(args.endpoint)
    command = [
        renode_exe,
        "--disable-gui",
        "--plain",
        "-P",
        "-1",
        "-e",
        f'logLevel 0; $quantum="0.001"; include @{resc}; emulation CreateExternalControlServer "embeddyn" {endpoint.port}',
    ]
    print("Starting Renode:")
    print("  " + " ".join(command))
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    output_lines: list[str] = []

    def collect_output() -> None:
        if process.stdout is None:
            return
        for line in process.stdout:
            output_lines.append(line)

    collector = threading.Thread(target=collect_output, name="renode-output", daemon=True)
    collector.start()
    process.renode_output_lines = output_lines  # type: ignore[attr-defined]

    deadline = time.time() + args.renode_startup_wait
    print("Waiting for the Renode External Control listener...")
    while time.time() < deadline:
        if any("Listening for connections on port" in line for line in output_lines):
            print("Renode is ready")
            return process
        if process.poll() is not None:
            output = "".join(output_lines)
            raise RuntimeError(f"Renode exited during startup with code {process.returncode}\n{output}")
        time.sleep(0.1)
    output = "".join(output_lines)
    process.terminate()
    raise RuntimeError(
        f"Renode did not open the External Control listener within {args.renode_startup_wait:.1f} s\n{output}"
    )


def stop_renode(process: subprocess.Popen | None) -> None:
    if process is None:
        return
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    if os.environ.get("RENODE_TEST_VERBOSE"):
        output = "".join(getattr(process, "renode_output_lines", []))
        if output.strip():
            print("\n--- Renode output ---")
            print(output.rstrip())


def run_test(args: argparse.Namespace) -> int:
    if args.endpoint:
        os.environ[ENDPOINT_ENV] = args.endpoint

    endpoint = parse_endpoint(args.endpoint)
    print(f"Renode endpoint: {endpoint.describe()}")
    print(f"python-can backend requested through Network: {args.backend!r}")

    frames: list[dict[str, object]] = []
    frames_lock = threading.Lock()

    def on_status(received_id: int, data, timestamp: float) -> None:
        payload = bytes(data)
        frame = {
            "time": timestamp,
            "id": received_id,
            "data": payload,
            "decoded": decode_servo_status(payload),
        }
        with frames_lock:
            frames.append(frame)

    network = Network()
    renode_process = None
    send_error = None
    sent_at = None
    faulted_before_send = False
    try:
        renode_process = start_renode(args)
        network.connect(
            bustype=args.backend,
            baudrate=args.baudrate,
            rx_timeout=args.rx_timeout,
        )
        print(f"Connected bus: {type(network.bus).__module__}.{type(network.bus).__name__}")
        print(f"Bus channel:   {network.bus.channel_info}")
        network.subscribe(args.status_id, on_status)

        print(f"Collecting baseline for up to {args.baseline_time:.1f} s...")
        baseline_end = time.time() + args.baseline_time
        while time.time() < baseline_end:
            time.sleep(0.1)
            with frames_lock:
                faulted_before_send = any(frame["decoded"].get("fault") == 1 for frame in frames)
            if faulted_before_send or args.no_command:
                break
        print(f"  fault active before command: {'yes' if faulted_before_send else 'no'}")

        if not args.no_command:
            command_data = bytes.fromhex(args.command_data.replace(" ", ""))
            print(f"Sending command 0x{args.command_id:X}: {command_data.hex() or '<empty>'}")
            try:
                sent_at = time.time()
                network.send_message(args.command_id, command_data)
            except Exception as error:  # reported and turned into a failing test below
                send_error = error
                print(f"TX failed: {error}")

        remaining = max(args.duration - args.baseline_time, 0.1)
        print(f"Collecting frames for another {remaining:.1f} s...")
        end = time.time() + remaining
        printed = 0
        while time.time() < end:
            time.sleep(0.1)
            with frames_lock:
                pending = frames[printed:]
                printed = len(frames)
            for frame in pending:
                print(
                    f"RX 0x{frame['id']:03X}  {frame['data'].hex():<16}  "
                    + format_status(frame["decoded"])
                )
    finally:
        try:
            network.disconnect()
        except Exception:
            pass
        stop_renode(renode_process)

    with frames_lock:
        all_frames = list(frames)
    status_count = len(all_frames)
    faulted_before = faulted_before_send
    clear_observed = False
    if sent_at is not None:
        clear_observed = any(
            frame["time"] >= sent_at and frame["decoded"].get("fault") == 0
            for frame in all_frames
        )

    print("\nResult:")
    print(f"  status frames received: {status_count}")
    print(f"  firmware fault seen:    {'yes' if faulted_before else 'no'}")
    if args.no_command:
        tx_text = "not requested"
    elif send_error is not None:
        tx_text = f"failed ({send_error})"
    elif clear_observed:
        tx_text = "verified: firmware fault was cleared after the command"
    elif faulted_before:
        tx_text = "not verified: command was accepted, but no fault=0 status followed"
    else:
        tx_text = "accepted, but not behavior-verifiable because no firmware fault was active"
    print(f"  transmit check:         {tx_text}")

    rx_ok = status_count >= args.min_status_frames
    tx_ok = args.no_command or send_error is None
    effect_ok = args.no_command or not args.require_clear_effect or clear_observed
    ok = rx_ok and tx_ok and effect_ok
    print(f"  verdict:                {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Test the Renode CAN backend through the normal CANUSB/Network path.",
    )
    parser.add_argument(
        "--endpoint",
        default=os.environ.get(ENDPOINT_ENV) or os.environ.get("RENODE_CAN") or "127.0.0.1:21234/l476/extcan",
        help="Renode endpoint as host:port/machine/peripheral (default: %(default)s)",
    )
    parser.add_argument(
        "--backend",
        default="canusb",
        choices=("canusb", "renode"),
        help="Use 'canusb' to test the GUI-compatible transparent redirection (default: %(default)s)",
    )
    parser.add_argument("--baudrate", type=int, default=500, help="CAN baud rate in kbit/s")
    parser.add_argument("--rx-timeout", type=int, default=100, help="RX timeout in ms")
    parser.add_argument("--duration", type=float, default=4.0, help="Total collection time in seconds")
    parser.add_argument("--baseline-time", type=float, default=2.0, help="Maximum collection time before sending the command")
    parser.add_argument("--min-status-frames", type=int, default=3, help="Minimum status frames required for PASS")
    parser.add_argument("--status-id", type=can_id, default=STATUS_ID, help="Status frame CAN ID (default: 0x101)")
    parser.add_argument("--command-id", type=can_id, default=COMMAND_ID, help="Command frame CAN ID (default: 0x200)")
    parser.add_argument("--command-data", default="01", help="Command payload as hex bytes (default: %(default)s)")
    parser.add_argument("--no-command", action="store_true", help="Only test reception; do not transmit a command")
    parser.add_argument(
        "--no-require-clear-effect",
        dest="require_clear_effect",
        action="store_false",
        help="Do not fail the test when the fault-clear effect is not observable",
    )
    parser.add_argument("--start-renode", action="store_true", help="Start Renode before connecting")
    parser.add_argument("--renode-exe", help="Path to renode.exe; may also be set as RENODE_EXE")
    parser.add_argument("--resc", help="Path to the Renode .resc platform script; may also be set as RENODE_RESC")
    parser.add_argument("--renode-startup-wait", type=float, default=10.0, help="Maximum seconds to wait for the Renode listener")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run_test(args)
    except KeyboardInterrupt:
        print("\nInterrupted")
        return 130
    except Exception as error:
        print(f"ERROR: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
