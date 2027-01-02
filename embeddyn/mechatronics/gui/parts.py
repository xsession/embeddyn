"""Parts library of the Lab: simulator instances, live controls, instruments and 3-D bodies.

A part is a template. `instantiate_part` turns it into a schematic node with
ports and the project signals it owns. Four kinds exist:

* ``instance``: a co-simulation instance (python plant, Renode MCU, ngspice
  circuit, Webots world, FMU, CSV replay). Saved under ``instances:``.
* ``source``: a live operator control (slider, switch). Its signal is held at
  the control's value during a run (`CoSimulationOrchestrator.forced`).
* ``instrument``: an observer wired to signals (oscilloscope, meter, logic
  analyser, X-Y plotter, gauge, LED). It never changes the simulation.
* ``scene``: a body in the 3-D view whose pose follows signals.

Only ``instance`` parts reach the simulator; the other kinds, and the layout,
live in ``metadata.gui`` of the project file.
"""
from __future__ import annotations

import copy
import inspect
import os
from pathlib import Path
from typing import Any

from . import bodymodel, panelmodel

EXAMPLES = Path(__file__).resolve().parents[3] / "examples" / "mechatronics"

# Units of the python plants' ports (plants don't declare them).
PORT_UNITS: dict[str, dict[str, str]] = {
    "MotorEncoder": {"angle": "rad", "speed": "rad/s", "position": "rad", "speed_estimate": "rad/s", "count": "1", "a": "1", "b": "1",
                     "z": "1", "u": "1", "v": "1", "w": "1", "sin": "V", "cos": "V", "word": "1", "turns": "1", "error": "rad"},
    "RCServo": {"pulse_width": "s", "load_torque": "N*m", "supply": "V", "angle": "rad", "angle_deg": "deg",
                "speed": "rad/s", "target_angle": "rad", "current": "A", "motor_voltage": "V", "power": "W",
                "feedback_voltage": "V", "output_torque": "N*m", "supply_current": "A"},
    "DCMotorRL": {"supply": "V", "speed": "rad/s", "current": "A", "voltage": "V", "power": "W",
                  "torque": "N*m", "back_emf": "V"},
    "GearedDrivetrain": {"motor_torque": "N*m", "load_torque": "N*m", "motor_angle": "rad", "motor_speed": "rad/s",
                         "motor_acceleration": "rad/s^2", "load_angle": "rad", "load_speed": "rad/s",
                         "shaft_torque": "N*m", "friction_torque": "N*m", "dissipated_power": "W", "stored_energy": "J"},
    "ThermalRC": {"current": "A", "ambient": "degC", "temperature": "degC", "resistance": "ohm", "copper_loss": "W"},
    "ServoPulseGenerator": {"angle_deg": "deg", "pulse_width": "s"},
    "HBridgePWM": {"in1": "1", "in2": "1", "duty": "1"},
    "PIController": {},
    "FunctionGenerator": {"gate": "1"},
    "I2cMaster": {"temperature": "degC"}, "Tmp102": {"temperature": "degC"},
    "ModbusMaster": {"setpoint": "degC", "temperature": "degC", "pressure": "bar"},
    "ModbusSlave": {"temperature": "degC", "pressure": "bar", "setpoint": "degC"},
    "NmeaReader": {"lat": "deg", "lon": "deg", "speed_kn": "kn"},
    "SpiMaster": {"ax": "g", "ay": "g", "az": "g"}, "Lis3dh": {"ax": "g", "ay": "g", "az": "g"},
    "EthIo": {"value": "bar"}, "EthPlc": {"value": "bar"},
}

from ..cryo.catalog import parts as _cryo_parts  # noqa: E402
from ..drives.catalog import UNITS as _DRIVE_UNITS, parts as _drive_parts  # noqa: E402
from ..motors import PORT_UNITS as _MOTOR_UNITS  # noqa: E402
from ..radar.catalog import parts as _radar_parts  # noqa: E402

PORT_UNITS.update(_MOTOR_UNITS)
PORT_UNITS.update(_DRIVE_UNITS)
PORT_UNITS["TwinMonitor"] = {"match": "%"}

# Comms boards: (class, part id, name, category, icon, description, {event port: default topic}). Event
# outputs publish on, event inputs subscribe to the topic, so boards dropped together share a bus at once.
_C = "embeddyn.mechatronics.comms."
_BOARDS = [
    (_C + "can:CanBus", "can_bus", "CAN bus (arbitration)", "Buses", "bus",
     "Arbitrates the boards' frames (exact bit timing) and puts them on the wire topic.", {"tx": "can.tx", "wire": "can"}),
    (_C + "can:CanRestbus", "can_restbus", "CAN restbus", "Buses", "bus",
     "Sends the frames of absent nodes on a schedule.", {"tx": "can.tx", "rx": "can"}),
    (_C + "boards:CanopenMaster", "canopen_master", "CANopen master", "Wired boards", "chip",
     "NMT master, SYNC, SDO client, heartbeat watch.", {"can_tx": "can.tx", "can_rx": "can"}),
    (_C + "boards:AxisNode", "canopen_axis", "CANopen axis node", "Wired boards", "chip",
     "Follows the RPDO set-point, reports status and position on SYNC.", {"can_tx": "can.tx", "can_rx": "can"}),
    (_C + "boards:SensorNode", "canopen_sensor", "CANopen sensor node", "Wired boards", "chip",
     "Distance and temperature TPDOs, EMCY on over-temperature.", {"can_tx": "can.tx", "can_rx": "can"}),
    (_C + "boards:BleGateway", "ble_gateway", "CANopen → BLE gateway", "Radio boards", "radio",
     "Listens to the CANopen network and advertises a status record over BLE.",
     {"can_tx": "can.tx", "can_rx": "can", "ble": "ble"}),
    (_C + "boards:WifiBridge", "wifi_bridge", "BLE → Wi-Fi bridge", "Radio boards", "radio", "",
     {"ble": "ble", "wifi_tx": "wifi", "wifi_rx": "wifi"}),
    (_C + "boards:AccessPoint", "wifi_ap", "Wi-Fi access point (open)", "Radio boards", "radio", "",
     {"wifi_tx": "wifi", "wifi_rx": "wifi"}),
    (_C + "rf_boards:WpaAccessPoint", "wpa_ap", "Wi-Fi access point (WPA2)", "Radio boards", "radio",
     "WPA2-PSK access point with the 4-way handshake and CCMP data.", {"wifi_tx": "wifi", "wifi_rx": "wifi"}),
    (_C + "rf_boards:WpaStation", "wpa_station", "Wi-Fi station (WPA2)", "Radio boards", "radio",
     "Joins a WPA2 network and sends encrypted data.", {"wifi_tx": "wifi", "wifi_rx": "wifi"}),
    (_C + "rf_boards:Deauther", "deauther", "Wi-Fi deauther", "Radio boards", "radio", "", {"wifi_tx": "wifi"}),
    (_C + "rf_boards:BleBeacon", "ble_beacon", "BLE beacon", "Radio boards", "radio",
     "iBeacon / Eddystone advertiser.", {"ble": "ble"}),
    (_C + "rf_boards:BleSensor", "ble_sensor", "BLE sensor", "Radio boards", "radio",
     "Advertises readings, answers scan requests.", {"ble": "ble", "ble_rx": "ble"}),
    (_C + "rf_boards:BlePhone", "ble_phone", "BLE phone (scanner)", "Radio boards", "radio",
     "Scans and connects (CONNECT_IND).", {"ble": "ble", "ble_rx": "ble"}),
    (_C + "rf_boards:NfcReader", "nfc_reader", "NFC reader (ISO 14443-A)", "Radio boards", "radio",
     "REQA, anticollision, SELECT, READ of a Type 2 tag.", {"tx": "nfc", "rx": "nfc"}),
    (_C + "rf_boards:Type2Tag", "nfc_tag", "NFC tag (NTAG213)", "Radio boards", "radio",
     "Type 2 tag with an NDEF record.", {"tx": "nfc", "rx": "nfc"}),
    (_C + "rf_boards:Em4100Card", "em4100", "125 kHz card (EM4100)", "Radio boards", "radio", "", {"tx": "rfid"}),
    (_C + "rf_boards:Gen2Reader", "gen2_reader", "UHF RFID reader (Gen2)", "Radio boards", "radio",
     "EPC Gen2 inventory: Query, RN16, ACK, EPC.", {"tx": "rfid", "rx": "rfid"}),
    (_C + "rf_boards:Gen2Tags", "gen2_tags", "UHF RFID tags (Gen2)", "Radio boards", "radio", "", {"tx": "rfid", "rx": "rfid"}),
    (_C + "rf_boards:LoraNode", "lora_node", "LoRaWAN node", "Radio boards", "radio",
     "Class A end device: encrypted uplinks, MIC.", {"tx": "lora", "rx": "lora"}),
    (_C + "rf_boards:LoraGateway", "lora_gateway", "LoRaWAN gateway", "Radio boards", "radio", "", {"tx": "lora", "rx": "lora"}),
    (_C + "i2c:I2cMaster", "i2c_master", "I2C master (MCU)", "Wired boards", "chip", "", {"tx": "i2c", "rx": "i2c"}),
    (_C + "i2c:Tmp102", "tmp102", "TMP102 sensor (I2C)", "Wired boards", "thermo", "", {"tx": "i2c", "rx": "i2c"}),
    (_C + "spi:SpiMaster", "spi_master", "SPI master (MCU)", "Wired boards", "chip", "", {"tx": "spi", "rx": "spi"}),
    (_C + "spi:Lis3dh", "lis3dh", "LIS3DH accelerometer (SPI)", "Wired boards", "chip", "", {"tx": "spi", "rx": "spi"}),
    (_C + "serial:GpsReceiver", "gps", "GPS module (UART NMEA)", "Wired boards", "radio", "", {"tx": "uart"}),
    (_C + "serial:NmeaReader", "nmea_reader", "NMEA reader (MCU UART)", "Wired boards", "chip", "", {"rx": "uart"}),
    (_C + "serial:ModbusMaster", "modbus_master", "Modbus RTU master (PLC)", "Wired boards", "chip", "",
     {"tx": "rs485", "rx": "rs485"}),
    (_C + "serial:ModbusSlave", "modbus_slave", "Modbus RTU slave (drive)", "Wired boards", "chip", "",
     {"tx": "rs485", "rx": "rs485"}),
    (_C + "ethernet:EthPlc", "eth_plc", "Ethernet PLC (Modbus/TCP)", "Wired boards", "chip", "", {"tx": "eth", "rx": "eth"}),
    (_C + "ethernet:EthIo", "eth_io", "Ethernet remote I/O", "Wired boards", "chip", "", {"tx": "eth", "rx": "eth"}),
    # hardware on this computer (hil/): the Hardware workspace sets them up
    ("embeddyn.mechatronics.hil.real:RealBoard", "real_board", "Real board (serial or network)", "Real hardware", "board",
     "A board, sensor or motor drive that prints and reads lines name=value. It gets safe values until you arm it.", {}),
    ("embeddyn.mechatronics.hil.probe:RealChip", "real_chip", "Real microcontroller (debug probe)", "Real hardware", "mcu",
     "Variables of the firmware on a real chip, read and written over an ST-LINK or another OpenOCD probe while it runs.", {}),
    ("embeddyn.mechatronics.hil.real:RealSerial", "real_serial", "Real serial port", "Real hardware", "terminal",
     "A serial port of this computer as a UART line: a real device talks with the emulated firmware.", {"tx": "uart", "rx": "uart"}),
    ("embeddyn.mechatronics.hil.real:RealCan", "real_can", "Real CAN adapter", "Real hardware", "bus",
     "A CAN adapter of this computer as a CAN bus: real nodes and emulated ones on one bus.", {"tx": "can", "rx": "can"}),
]

_PLANTS = [
    # (class reference, part id, name, category, domain, icon, description)
    ("embeddyn.mechatronics.plants:RCServo", "rc_servo", "RC servo", "Mechanical", "mechanical", "servo",
     "Hobby servo: pulse decoder, amplifier, DC motor, 200:1 gearbox, horn, feedback pot."),
    ("embeddyn.mechatronics.plants:GearedDrivetrain", "drivetrain", "Geared drivetrain", "Mechanical", "mechanical",
     "gear", "Rotor, gearbox with backlash, compliant shaft, load with friction, encoder."),
    ("embeddyn.mechatronics.plants:DCMotorRL", "dc_motor_rl", "DC motor (armature)", "Electrical", "electrical",
     "motor", "PWM-driven armature circuit L di/dt = duty*V - R i - Ke w."),
    ("embeddyn.mechatronics.plants:HBridgePWM", "h_bridge", "H-bridge (2 PWM inputs)", "Electrical", "electrical",
     "circuit", "Sign-magnitude bridge: duty = IN1 - IN2, for firmware driving two PWM channels."),
    ("embeddyn.mechatronics.plants:ThermalRC", "thermal_rc", "Winding thermal RC", "Thermal", "thermal", "thermo",
     "First-order copper heating with R(T) feedback."),
    ("embeddyn.mechatronics.plants:PIController", "pi_controller", "PI controller", "Controllers", "firmware", "chip",
     "Continuous PI with clamp and anti-windup (software controller)."),
    ("embeddyn.mechatronics.gui.sources:ServoPulseGenerator", "servo_pulse_gen", "Servo pulse generator",
     "Controllers", "firmware", "chip", "Angle command (deg) to RC pulse width, a software servo controller."),
    ("embeddyn.mechatronics.gui.sources:FunctionGenerator", "function_generator", "Function generator", "Sources",
     "environment", "wave", "Sine, square, triangle, sawtooth, step, ramp, pulse or DC, computed in the simulation."),
    ("embeddyn.mechatronics.plants:TwinMonitor", "twin_monitor", "Twin monitor", "Controllers", "firmware", "chip",
     "Compares a measured value (a CSV replay, a sensor) with the model's: error, RMS, drift, match in % and an alarm."),
    ("embeddyn.mechatronics.drones.plant:Quadcopter", "quadcopter", "Quadcopter", "Mechanical", "mechanical", "gear",
     "A drone of the Drone workspace: battery, four motors and propellers, rigid body, track. Duties in; gyro, acceleration and flight path out."),
    ("embeddyn.mechatronics.drones.plant:Hand", "drone_hand", "Hand on a drone's sticks", "Controllers", "environment", "chip",
     "Holds a drone at the place that is asked for, by its sticks: for trying a flight controller's firmware."),
    ("embeddyn.mechatronics.drones.plant:Radio", "crsf_radio", "Radio receiver (CRSF)", "Controllers", "environment", "terminal",
     "Sticks and switches in, CRSF frames out over a UART (420000 baud). `lost` takes the link away.", {"rx": "uart"}),
    ("embeddyn.mechatronics.discs.plant:Mechanism", "disc_mechanism", "Disc writer (mechanics)", "Mechanical", "mechanical", "gear",
     "Motor, sled, lens and laser of a CD, DVD or Blu-ray writer, with a disc. PWM and switches in, frames of the front-end chip out over a UART.", {"rx": "uart"}),
]

_INSTRUMENTS = [
    ("oscilloscope", "Oscilloscope", "scope", 4, "Four channels; roll or sweep timebase; stacked or overlaid traces.",
     {"timebase": 0.5, "mode": "roll", "layout": "stack"}),
    ("multimeter", "Multimeter", "meter", 1, "Instantaneous, mean, min, max and RMS of one signal.",
     {"mode": "value"}),
    ("logic_analyser", "Logic analyser", "logic", 8, "Eight digital channels with a threshold.",
     {"threshold": 0.5, "timebase": 0.5}),
    ("xy_plotter", "X-Y plotter", "xy", 2, "Plots channel B against channel A (phase portraits, loci).", {}),
    ("gauge", "Gauge", "gauge", 1, "Analog dial with a configurable range.", {"minimum": -1.0, "maximum": 1.0}),
    ("led", "LED", "led", 1, "Lights when the signal exceeds the threshold.", {"threshold": 0.5, "color": "#ff3b30"}),
    ("data_table", "Watch table", "table", 8, "Live values of up to eight signals.", {}),
    ("serial_monitor", "Serial monitor", "terminal", 1, "UART console of a Renode MCU: received lines and a send box.",
     {"line_end": "CRLF"}),
    ("display", "LCD display", "lcd", 1, "Frames a Renode MCU shows on its LCD (wire a `displays` signal to A).",
     {"rotate": 0}),
    ("speaker", "Speaker", "speaker", 1,
     "Plays its signal: a dev board's speaker, a buzzer on a GPIO or PWM pin of a Renode MCU, or any recorded signal.",
     {"volume": 0.5, "muted": False, "high_pass": 20.0, "gain": 1.0}),
    ("camera_view", "Camera", "camera", 1, "The picture of a camera on a machine, or of a display: record it to a video file, take a photo, stream it live.",
     {"grid": ""}),
    ("scan_view", "Scan viewer", "scan", 1, "The images of a CT, PET and SPECT over each other, in three cuts. Click sets the cross, the wheel goes through the body, and DICOM downloads the files.",
     {"over": "PT", "window": "soft", "strength": 70}),
    ("tof_view", "ToF camera", "tof", 1, "The picture of a time-of-flight camera on a machine: distances in colours, and as numbers under the mouse.", {}),
    ("lidar_view", "Lidar", "lidar", 1, "The scans of a lidar on a machine from above, with the nearest thing and the distance under the mouse.",
     {"reach": "", "trail": "1"}),
    ("radar_view", "Radar screen", "ppi", 2, "What a radar hears around it, north at the top, with its plots and tracks: A the radar's lines, B the tracks. The mouse tells range, bearing, speed and course.",
     {"reach": "", "glow": "1", "tracks": "1"}),
    ("beam_view", "Beam pattern", "array", 1, "The beam of a dish or an array as it is now: across and upwards, with its side lobes and nulls.", {"form": "polar"}),
    ("topology_view", "Radio topology", "net", 2, "A radio network as a map: the boards, who hears whom, how strong and how much comes through. A the shared air of an emulation, B the console of a mesh node. Drag a board, or switch its radio off, while it runs.",
     {"view": "air", "label": "dbm"}),
    ("microphone_view", "Microphone analyser", "mic", 1, "What a microphone on a machine hears, or any signal as sound: wave, spectrum, waterfall; listen, or save it as WAV.",
     {"volume": 0.5, "muted": True, "gain": 1.0}),
]

_PANELS = [                                              # front panels (panelmodel.py): one's own, and ready ones
    (panelmodel.PART, "Own instrument", "scope", panelmodel.STARTER,
     "A front panel of your own: channels, formulas over them, and traces, dials, bars, lamps and numbers on a grid. Add component, Instrument edits it."),
    ("led_array", "LED array", "led", panelmodel.LEDS,
     "Up to 16 LEDs, each with its label and a time plot of when it was on."),
]

_SCENE = [
    ("scene_servo", "Servo + arm", "servo", ["angle"], "Servo body with a horn and arm that turn with the angle.",
     {"length": 0.12, "unit": "auto", "color": "#2f6fdf"}),
    ("scene_motor", "Motor shaft", "motor", ["angle"], "Motor can with a marked shaft and flywheel.",
     {"radius": 0.05, "unit": "auto", "color": "#9a9a9a"}),
    ("scene_pendulum", "Pendulum / arm link", "pendulum", ["angle"],
     "Rod and bob hinged on a horizontal axis; offset 90 deg makes angle 0 horizontal (robot-arm joint).",
     {"length": 0.25, "unit": "auto", "color": "#e0a020", "offset": 0.0}),
    ("scene_cart", "Wheeled cart", "cart", ["position", "heading"], "Two-wheel cart that drives along the floor.",
     {"wheel_radius": 0.04, "unit": "auto", "color": "#3aa860"}),
    ("scene_slider", "Linear slide", "linear", ["position"], "Carriage on a rail (m).",
     {"stroke": 0.3, "color": "#c04040"}),
    ("scene_lamp", "Lamp", "lamp", ["value"], "Glows with the signal (0..1 or over threshold).",
     {"threshold": 0.5, "color": "#ffd60a"}),
    ("scene_gauge", "3-D bar", "bar", ["value"], "Bar whose height follows a signal.",
     {"minimum": 0.0, "maximum": 1.0, "color": "#7d5fff"}),
    ("scene_part", "Arduino part", "part", ["value", "frame"],
     "A part of the Arduino catalog drawn to scale (set `component` to its catalog id, e.g. servo-sg90, hc-sr04, "
     "arduino-uno-r3). The value turns its moving piece (servo horn, motor shaft; deg or rad) or lights its LEDs (0..1). "
     "A display shows the frames of the display signal wired to `frame` on its glass, dot for dot; NeoPixels take the "
     "colours of their LEDs from it.",
     {"component": "servo-sg90", "scale": 1.0, "unit": "auto"}),
    (bodymodel.PART, "Own 3-D body", "model", ["angle"],
     "A body of your own: shapes with parameters, constraints that hold them together, and joints that signals move. "
     "Add component, 3-D body edits it.", {"unit": "auto", "model": bodymodel.STARTER}),
]


def _plant_part(reference: str, part_id: str, name: str, category: str, domain: str, icon: str,
                description: str, topics: dict[str, str] | None = None) -> dict[str, Any]:
    from ..adapters.python_model import load_plant_class
    cls = load_plant_class(reference)
    units = PORT_UNITS.get(cls.__name__) or getattr(cls, "units", {})
    parameters = {}
    for pname, param in inspect.signature(cls.__init__).parameters.items():
        if pname == "self" or param.default is inspect.Parameter.empty:
            continue
        value = param.default
        if isinstance(value, (int, float, str)) and not isinstance(value, bool):
            parameters[pname] = value
        elif isinstance(value, (tuple, list)):
            parameters[pname] = list(value)
    ports = [{"name": p, "direction": "in", "unit": units.get(p, "")} for p in getattr(cls, "inputs", ())]
    ports += [{"name": p, "direction": "out", "unit": units.get(p, "")} for p in getattr(cls, "outputs", ())]
    topics = topics or {}
    events = {p: topics[p] for p in getattr(cls, "event_outputs", ()) if p in topics}
    subscribe = {p: topics[p] for p in getattr(cls, "event_inputs", ()) if p in topics}
    ports += [{"name": f"event:{p}", "direction": "in", "unit": "", "kind": "event"} for p in getattr(cls, "event_inputs", ())]
    ports += [{"name": f"{'uart' if p in getattr(cls, 'text_outputs', ()) else 'event'}:{p}", "direction": "out", "unit": "", "kind": "event"} for p in getattr(cls, "event_outputs", ())]
    options: dict[str, Any] = {"backend": "python", "max_step": 1.0e-4, "parameters": {}, "inputs": {}, "outputs": {}}
    if events:
        options["events"] = events
    if subscribe:
        options["subscribe"] = subscribe
    return {
        "id": part_id, "name": name, "category": category, "kind": "instance", "domain": domain, "icon": icon,
        "description": (description or ((cls.__doc__ or "").strip().splitlines() or [name])[0]),
        "template": {"domain": domain, "model": reference, "options": options},
        "parameters": parameters, "ports": ports,
    }


def setup_parts() -> list[dict[str, Any]]:
    """The sources, instruments and 3-D bodies: parts that are settings, no simulation (the base of partkinds.py's)."""
    from ..devboards import MICROPHONE_SETTINGS
    parts: list[dict[str, Any]] = [
        {"id": "slider", "name": "Slider / potentiometer", "category": "Sources", "kind": "source", "icon": "slider",
         "description": "Live control: drag it while the simulation runs.",
         "ports": [{"name": "value", "direction": "out", "unit": ""}],
         "settings": {"minimum": 0.0, "maximum": 1.0, "value": 0.0, "unit": "", "step": 0.0}},
        {"id": "switch", "name": "Switch / push button", "category": "Sources", "kind": "source", "icon": "switch",
         "description": "Live two-state control (off value / on value).",
         "ports": [{"name": "value", "direction": "out", "unit": ""}],
         "settings": {"off": 0.0, "on": 1.0, "value": 0.0, "momentary": False, "unit": ""}},
        {"id": "microphone", "name": "Microphone", "category": "Sources", "kind": "source", "icon": "mic",
         "description": "The computer's microphone, a tone, noise or a WAV file, as volts (bias + swing * sound) on an ADC "
                        "channel of a Renode MCU, or one value per step for any other signal.",
         "ports": [{"name": "value", "direction": "out", "unit": ""}],
         "settings": {**MICROPHONE_SETTINGS, "bias": 1.65, "swing": 1.65}},
    ]
    for part_id, name, icon, channels, description, settings in _INSTRUMENTS:
        letters = "ABCDEFGH"
        parts.append({"id": part_id, "name": name, "category": "Instruments", "kind": "instrument", "icon": icon,
                      "description": description, "settings": settings,
                      "ports": [{"name": letters[i], "direction": "in", "unit": ""} for i in range(channels)]})
    for part_id, name, icon, model, description in _PANELS:
        parts.append({"id": part_id, "name": name, "category": "Instruments", "kind": "instrument", "icon": icon, "description": description,
                      "settings": {"model": copy.deepcopy(model)}, "ports": panelmodel.pins(model),
                      **({"base": panelmodel.PART} if part_id != panelmodel.PART else {})})
    for part_id, name, icon, inputs, description, settings in _SCENE:
        parts.append({"id": part_id, "name": name, "category": "3-D bodies", "kind": "scene", "icon": icon,
                      "description": description, "settings": {"x": 0.0, "z": 0.0, "yaw": 0.0, **settings},
                      "ports": [{"name": p, "direction": "in", "unit": ""} for p in inputs]})
    return parts


def part_library(made: bool = True) -> list[dict[str, Any]]:
    """Every part that can be placed; ``made=False`` without those of the specialised editors (partkinds.py)."""
    parts = [_plant_part(*spec) for spec in _PLANTS]
    parts += [_plant_part(ref, pid, name, category, "firmware" if category != "Buses" else "electrical", icon, text, topics)
              for ref, pid, name, category, icon, text, topics in _BOARDS]
    parts.append({"id": "bus", "name": "Bus / radio channel", "category": "Buses", "kind": "bus", "icon": "bus",
                  "description": "An event topic boards publish on and subscribe to (CAN, UART, I2C, SPI, RS-485, "
                                 "Ethernet, BLE, Wi-Fi…). Wire ⇄ pins to it.", "ports": []})
    servo_fw = EXAMPLES / "firmware" / "rc-servo-l476.elf"
    parts += [
        {"id": "stm32l476_servo_fw", "name": "STM32L476 servo firmware", "category": "Controllers", "kind": "instance",
         "domain": "firmware", "icon": "mcu",
         "description": "Renode STM32L476 running the RC-servo firmware (ADC in, TIM2 pulse and fault LED out)."
                        + ("" if servo_fw.exists() else " Build it first: make -C examples/mechatronics/firmware/rc-servo-l476"),
         "template": {"domain": "firmware", "options": {
             "backend": "renode", "launch": True, "machine": "l476", "port": 21240,
             "script": str(EXAMPLES / "renode" / "stm32l476-servo.resc"),
             "firmware": str(servo_fw),
             "bindings": str(EXAMPLES / "bindings" / "renode-rc-servo.yaml"),
             "variables": {"quantum": "0.00001"}}}},
        {"id": "renode_mcu", "name": "Renode MCU (generic)", "category": "Controllers", "kind": "instance",
         "domain": "firmware", "icon": "mcu",
         "description": "Any Renode platform: set script (.resc), firmware (.elf), machine and a bindings file.",
         "template": {"domain": "firmware", "options": {"backend": "renode", "launch": True, "port": 21250,
                                                        "script": "", "firmware": "", "bindings": ""}}},
        {"id": "ngspice_circuit", "name": "SPICE circuit (ngspice)", "category": "Electrical", "kind": "instance",
         "domain": "electrical", "icon": "circuit",
         "description": "Shared-library ngspice netlist; ports come from its bindings file.",
         "template": {"domain": "electrical", "model": "", "options": {"backend": "ngspice-shared", "bindings": ""}}},
        {"id": "webots_world", "name": "Webots world", "category": "Mechanical", "kind": "instance",
         "domain": "mechanical", "icon": "robot",
         "description": "Webots robot world (.wbt) driven through its bindings file.",
         "template": {"domain": "mechanical", "model": "", "options": {"backend": "webots", "headless": True,
                                                                       "port": 8765, "bindings": ""}}},
        {"id": "mujoco_model", "name": "MuJoCo model (MJCF)", "category": "Mechanical", "kind": "instance",
         "domain": "mechanical", "icon": "robot",
         "description": "Multibody physics with contacts and checkpoints; set model to an MJCF .xml and its "
                        "actuators, joints and sensors appear as pins.",
         "template": {"domain": "mechanical", "model": str(EXAMPLES / "mujoco" / "arm-joint.xml"),
                      "options": {"backend": "mujoco", "inputs": {}, "outputs": {}}}},
        {"id": "fmu", "name": "FMU (FMI 2/3)", "category": "Mechanical", "kind": "instance", "domain": "mechanical",
         "icon": "box", "description": "Functional Mock-up Unit; map its inputs and outputs in the inspector.",
         "template": {"domain": "mechanical", "model": "", "options": {"backend": "fmu", "inputs": {}, "outputs": {}}}},
        {"id": "replay_csv", "name": "CSV replay", "category": "Sources", "kind": "instance", "domain": "environment",
         "icon": "table", "description": "Plays recorded columns back as signals (time column first).",
         "template": {"domain": "environment", "model": "", "options": {"backend": "replay", "columns": {}}}},
    ]
    from ..devboards import parts as devboard_parts
    parts += [p for p in setup_parts() if p["kind"] == "source"]
    parts += devboard_parts()
    parts += [p for p in setup_parts() if p["kind"] != "source"]
    try:                                               # the component builder's parts (My parts)
        from .builder import library_parts
        parts += library_parts()
    except Exception:                                  # noqa: BLE001 - the library must load without them
        pass
    parts += display_module_parts()
    parts += actuator_parts()
    parts += emulation_parts()
    parts += encoder_parts()
    parts += motor_parts()
    parts += _drive_parts(_plant_part)                 # actuators, their drivers and power supplies
    parts += _radar_parts(_plant_part)                 # dishes, arrays, the radar behind them and its targets
    parts += _cryo_parts(_plant_part)                  # coolers, helium, magnets, dilution and what they keep cold
    try:
        from .control import parts as control_parts
        parts += control_parts()                     # the Control workspace's designs: a controller and its plant
    except Exception:                                  # noqa: BLE001 - numpy is optional for the library
        pass
    try:
        from ... import plugins
        parts += plugins.parts()
    except Exception:                                  # noqa: BLE001 - a plugin must not break the library
        pass
    from . import partlooks
    for part in parts:
        part["look"] = partlooks.key_of(part)            # its picture, and the 3-D body of an actuator
    if made:
        try:                                           # those of the specialised editors, and versions of the ones above
            from .partkinds import library_parts as made_parts
            parts += made_parts(parts)
        except Exception:                              # noqa: BLE001
            pass
    return parts


def encoder_parts() -> list[dict[str, Any]]:
    """The encoders (encoders.py): a generic one of any kind, and the usual motor encoders as presets."""
    from .. import encoders
    out = []
    generic = _plant_part("embeddyn.mechatronics.plants:MotorEncoder", "encoder", "Encoder (any kind)", "Sensors", "mechanical", "gear",
                          "A shaft encoder of any kind: incremental A/B/Z, hall U/V/W, absolute word, sin/cos or resolver; the measured "
                          "position, the speed estimate (difference, edge period, filter or PLL) and the pins' levels.")
    generic["nodeBase"] = "encoder"
    out.append(generic)
    for key, preset in encoders.PRESETS.items():
        spec = encoders.normal({"preset": key})
        part = _plant_part("embeddyn.mechatronics.plants:MotorEncoder", f"encoder_{key}", preset["name"], "Sensors", "mechanical", "gear",
                           f"{preset['note'][0].upper()}{preset['note'][1:]}. {encoders.counts_per_unit(spec):.6g} counts a "
                           f"{'metre' if spec['kind'] == 'incremental' and spec['linear'] else 'turn'} of the input.")
        part["template"]["options"]["parameters"] = {"preset": key, "speed_method": "period" if spec["kind"] in ("incremental", "hall") else "pll"}
        part["parameters"] = {**part["parameters"], **part["template"]["options"]["parameters"]}
        if spec["kind"] == "incremental" and spec["linear"]:
            for port in part["ports"]:
                port["unit"] = {"rad": "m", "rad/s": "m/s"}.get(port["unit"], port["unit"])
        from ..plants import MotorEncoder
        ins, outs = MotorEncoder.port_names(part["template"]["options"]["parameters"])
        part["ports"] = [port for port in part["ports"] if port["name"] in (*ins, *outs)]
        part["template"]["options"]["max_step"] = 1e-4
        part["nodeBase"] = "encoder"
        out.append(part)
    return out


MOTOR_PART = "motor_"


def motor_parts() -> list[dict[str, Any]]:
    """The motors (motors.py): one of each kind with its own parameters, and the presets of common sizes. The pins are
    the drive's (port_names): a duty, an inverter's three duties, dq voltages or currents, a V/f frequency, a sine."""
    from .. import motors
    out = []

    def make(kind: str, part_id: str, name: str, text: str, parameters: dict[str, Any], key: str) -> dict[str, Any]:
        cls = motors.KINDS[kind]["class"]
        part = _plant_part(motors.model_reference(kind), part_id, name, "Motors", "mechanical", "gear", text)
        part["parameters"] = {**part["parameters"], **parameters}
        part["template"]["options"]["parameters"] = dict(parameters)
        part["template"]["options"]["max_step"] = motors.MAX_STEP[kind]
        part["template"]["options"]["motor"] = key
        if hasattr(cls, "port_names"):
            ins, outs = cls.port_names(part["parameters"])
            part["ports"] = [port for port in part["ports"] if port["name"] in (*ins, *outs)]
        part["nodeBase"] = "motor"
        return part

    for kind, info in motors.KINDS.items():
        doc = (info["class"].__doc__ or "").strip().split("\n\n")[0].replace("\n", " ")
        out.append(make(kind, f"{MOTOR_PART}{kind}", info["title"], " ".join(doc.split()), {}, kind))
    for key, (kind, name, note, parameters) in motors.PRESETS.items():
        out.append(make(kind, f"{MOTOR_PART}{key}", name, f"{motors.KINDS[kind]['title']}: {note}.", parameters, key))
    return out


DISPLAY_PART = "displaymod_"
ACTUATOR_PART = "actuatormod_"
EMULATION_PART = "emulation_"


def emulation_parts() -> list[dict[str, Any]]:
    """The emulation assigner's emulations (``+ Emulation…``) as schematic parts: Renode with the platform and firmware,
    one pin a signal. The bindings are made when one is placed (instantiate_part), named after the instance."""
    try:
        from ..boardkit import emulations
        found = [(row, emulations.read(Path(row["file"]))) for row in emulations.listing() if not row.get("error")]
    except Exception:                                  # noqa: BLE001 - the library must load without them
        return []
    out = []
    for row, doc in found:
        what = ", ".join(f"{s['name']} ({emulations.WHATS[s['what']]['title'].split(' (')[0]})" for s in doc["signals"][:6])
        out.append({"id": EMULATION_PART + doc["id"], "name": doc["name"], "category": "Controllers", "kind": "instance",
                    "domain": "firmware", "icon": "mcu", "emulation": doc["id"],
                    "inputs": [s["name"] for s in doc["signals"] if emulations.WHATS[s["what"]]["direction"] == "input"],      # what a system can set
                    "initial": {s["name"]: s["initial"] for s in doc["signals"] if s.get("initial") is not None},
                    "description": f"Your Renode emulation of {doc['platform']}" + (f" running {Path(doc['firmware']).name}" if doc["firmware"] else "")
                                   + (f": {what}" if what else "") + ". Edit it with + Emulation….",
                    "template": {"domain": "firmware", "options": {"backend": "renode", "launch": True, "emulation": doc["id"]}}})
    return out


def actuator_parts() -> list[dict[str, Any]]:
    """The actuator designer's actuators (``+ Actuator…``) as schematic parts: the ActuatorModel plant (plants.py) with
    the actuator's values. On a board (``actuator:<id>``) the firmware drives it instead."""
    try:
        from ..boardkit import actuators
        actuators.register()
        found = [(row, actuators.read(Path(row["file"]))) for row in actuators.listing() if not row.get("error")]
    except Exception:                                  # noqa: BLE001 - the library must load without them
        return []
    out = []
    for row, doc in found:
        units = actuators.units(doc)
        mode = doc["motion"]["mode"]
        if mode in actuators.MOTOR_MODES:              # a motor: its motors.py model with the values from its datasheet
            from .. import motors
            try:
                reference, parameters = actuators.motor_model(doc)
            except (ValueError, actuators.ActuatorError):
                continue
            kind = {"erm": "vibration", "lra": "vibration"}.get(mode, mode)
            cls = motors.KINDS[kind]["class"]
            part = _plant_part(reference, ACTUATOR_PART + doc["id"], doc["name"], "Actuators", "mechanical", "gear",
                               f"Your actuator ({motors.KINDS[kind]['title']}, from its datasheet values): its pins are its "
                               "drive's (change the drive in the inspector). On a board it is the part kind actuator:" + doc["id"] + ".")
            part["parameters"] = {**part["parameters"], **parameters}
            part["template"]["options"]["parameters"] = dict(parameters)
            part["template"]["options"]["max_step"] = motors.MAX_STEP[kind]
            part["template"]["options"]["actuator"] = doc["id"]
            part["actuator"] = doc["id"]
            ins, outs = cls.port_names(part["parameters"])
            part["ports"] = [port for port in part["ports"] if port["name"] in (*ins, *outs)]
            out.append(part)
            continue
        command = {"dc": "duty -1..1", "servo": f"target ({units['position']})", "stepper": f"target ({units['position']})",
                   "solenoid": "on above 0.5"}[mode]
        part = _plant_part("embeddyn.mechatronics.plants:ActuatorModel", ACTUATOR_PART + doc["id"], doc["name"], "Actuators",
                           "mechanical", {"servo": "servo", "stepper": "motor", "solenoid": "box"}.get(mode, "motor"),
                           f"Your actuator ({mode}, {doc['motion']['type']}): command = {command}; load in {units['effort']}. "
                           "On a board it is the part kind actuator:" + doc["id"] + ".")
        part["template"]["options"]["parameters"] = actuators.plant_parameters(doc)
        part["template"]["options"]["actuator"] = doc["id"]          # the part again when the project is read (document.py)
        part["parameters"] = dict(part["template"]["options"]["parameters"])
        part["actuator"] = doc["id"]
        pin_units = {"command": "1" if mode in ("dc", "solenoid") else units["position"], "load": units["effort"], "supply": "V",
                     "position": units["position"], "speed": units["speed"], "current": "A", "effort": units["effort"], "power": "W",
                     "at_limit": "1", "si_position": units["si_position"]}
        for port in part["ports"]:
            port["unit"] = pin_units.get(port["name"], port["unit"])
        out.append(part)
    return out


def display_module_parts() -> list[dict[str, Any]]:
    """The display editor's modules (``+ Display…``) as schematic parts: a screen that shows the frames on its input.
    The controller and the pins live on a board, so the part's "Put on a board…" (inspector) adds the module to one and
    wires the board's frames to it."""
    try:
        from ..boardkit import displays
        displays.register()
        rows = displays.listing()
    except Exception:                                  # noqa: BLE001 - the library must load without them
        return []
    return [{"id": DISPLAY_PART + row["id"], "name": row["name"], "category": "Displays", "kind": "instrument", "icon": "lcd",
             "description": "Your display module: shows the frames of the board it is on. Put it on a board (inspector) "
                            "to choose the microcontroller and wire its pins.",
             "module": row["id"], "settings": {"rotate": 0, "module": row["id"]},
             "ports": [{"name": "A", "direction": "in", "unit": "", "kind": "event"}]}     # frames come as bus events
            for row in rows if not row.get("error")]


def _relative(value: str, root: Path) -> str:
    """Absolute library paths become relative to the project directory."""
    if not value or not os.path.isabs(value):
        return value
    try:
        return Path(os.path.relpath(value, root)).as_posix()
    except ValueError:                       # another drive on Windows
        return value


def state_machine_part(path: Path) -> dict[str, Any]:
    """A drawing of the States workspace as a part (statechart/plant.py); it reports its states on a trace topic."""
    part = _plant_part(str(path), "state_machine", path.stem, "Controllers", "firmware", "chip", "", {"trace": "trace"})
    part["template"]["options"]["max_step"] = 1.0
    return part


def _why_missing(part_id: str) -> str:
    """Why a part cannot be placed: an emulation with an error in it is not in the library."""
    if part_id.startswith(EMULATION_PART):
        from ..boardkit import emulations
        for row in emulations.listing():
            if EMULATION_PART + row["id"] == part_id and row.get("error"):
                return f"{row['name']} cannot be used yet: {row['error']}"
    return f"there is no part {part_id!r} in the library"


def _mechanism_body(part: dict[str, Any], node_id: str, outputs: dict[str, str], root: Path) -> dict[str, Any]:
    """The 3-D body of a mechanism or an actuator, on its pins."""
    from . import bodymodel
    body = instantiate_part(next(p for p in setup_parts() if p["id"] == bodymodel.PART), f"{node_id}_body", root)["node"]
    body["settings"]["model"] = copy.deepcopy(part["body"])
    units = {port["name"]: port["unit"] for port in part["ports"]}             # degrees and mm: the 3-D view knows them
    body["ports"] = [{**port, "unit": units.get(port["name"], port["unit"]), "signal": outputs.get(port["name"])} for port in bodymodel.pins(part["body"])]
    return {**body, "dx": 330, "dy": 0}


def instantiate_part(part_id: str | dict[str, Any], node_id: str, root: Path, signals: dict[str, Any] | None = None) -> dict[str, Any]:
    """A schematic node for `part_id` named `node_id`, plus the signals it creates.

    Python plant outputs get signals ``<node>.<output>`` right away; inputs stay
    unmapped (the plant default applies) until something is wired to them.
    """
    from . import partlooks
    from .document import instance_ports, valid_node_id
    if not valid_node_id(node_id):
        raise ValueError(f"invalid part name {node_id!r}: use letters, digits and _ (start with a letter)")
    if isinstance(part_id, dict):                # a part that is not in the library: state_machine_part()
        part, part_id = part_id, part_id["id"]
    else:
        parts = {part["id"]: part for part in part_library()}
        if part_id not in parts:
            raise LookupError(_why_missing(part_id))
        part = parts[part_id]
    if part.get("made") == "version":                    # a ready part with other values: that part, then the values
        done = instantiate_part(part["base"], node_id, root, signals)
        node, options = done["node"], done["node"]["spec"]["options"]
        node.update(part=part_id, icon=part.get("icon", node["icon"]))
        options["made"] = part["nodeBase"]
        if part["values"]:
            options["parameters"] = {**(options.get("parameters") or {}), **copy.deepcopy(part["values"])}
            node["ports"] = instance_ports(node["spec"], root, {**(signals or {}), **done["signals"]}, [])
        if part.get("firmware"):
            options["firmware"] = _relative(part["firmware"], root)
        if part.get("body"):                             # the shape that one gave it
            done["companions"] = [c for c in done.get("companions") or [] if c["id"] != f"{node_id}_body"] + [_mechanism_body(part, node_id, options.get("outputs") or {}, root)]
        return done
    own = part["nodeBase"] if part.get("made") else ""   # so that it opens in its editor again
    part_id = part.get("base", part_id)              # a set-up instrument is that instrument, with its settings
    new_signals: dict[str, Any] = {}
    node: dict[str, Any] = {"id": node_id, "kind": part["kind"], "part": part_id, "label": node_id,
                            "icon": part.get("icon", "box"), "x": 0, "y": 0}
    if part["kind"] == "system":
        raise ValueError("a system is placed as a whole (systemparts.place)")
    if part["kind"] == "bus":
        raise ValueError("a bus is added by the Lab (its topic is its name)")
    if part["kind"] == "instance":
        spec = copy.deepcopy(part["template"])
        options = spec.setdefault("options", {})
        for key in ("script", "firmware", "bindings"):
            if isinstance(options.get(key), str):
                options[key] = _relative(options[key], root)
        if spec.get("model") and os.path.isabs(str(spec["model"])):
            spec["model"] = _relative(str(spec["model"]), root)
        if options.get("backend") == "python":
            for port in part["ports"]:
                if port["direction"] == "out" and port.get("kind") != "event":
                    name = f"{node_id}.{port['name']}"
                    options["outputs"][port["name"]] = name
                    new_signals[name] = {"domain": spec["domain"], "unit": port["unit"], "initial": 0.0}
            if part_id == "rc_servo":           # the pot reads mid-rail at 0 deg
                new_signals[f"{node_id}.feedback_voltage"]["initial"] = 1.65
        if part.get("emulation"):                # the emulation assigner's: its bindings and consoles, named after the node
            from ..boardkit import emulations
            path = emulations.path_of(part["emulation"])
            if path is None:
                raise KeyError(part_id)
            doc = emulations.read(path)
            options.update(emulations.options(doc, node_id))
            units = emulations.units(doc)
            for item in doc["signals"]:
                inward = emulations.WHATS[item["what"]]["direction"] == "input"
                new_signals[f"{node_id}.{item['name']}"] = {"domain": "environment" if inward else "firmware",
                                                            "unit": units.get(item["name"], ""), "initial": float(item.get("initial") or 0.0)}
            for item in doc["displays"]:
                new_signals[f"{node_id}.{item['name']}"] = {"domain": "firmware", "kind": "event"}
        if part.get("made") == "electrical":     # a circuit of the electrical editor: its pins, named after the node
            from .partkinds import bindings as circuit_bindings
            options["inline_bindings"] = circuit_bindings(part["pins"], node_id)
            for pin in part["pins"]:
                new_signals[f"{node_id}.{pin['name']}"] = {"domain": "environment" if pin["direction"] == "in" else "electrical",
                                                           "unit": pin["unit"], "initial": 0.0}
        if part_id == "state_machine":
            options["events"] = {"trace": f"{node_id}.trace"}
            new_signals[f"{node_id}.trace"] = {"domain": spec["domain"], "kind": "event"}
        if part.get("made") in ("mechanism", "detector") or "control" in options:      # the pictures of its cameras, the lines of a radar
            for port in part.get("ports", []):
                if port["name"].startswith("uart:"):
                    eye = port["name"].partition(":")[2]
                    options.setdefault("events", {})[eye] = f"{node_id}.{eye}"
                    new_signals[f"{node_id}.{eye}"] = {"domain": spec["domain"], "kind": "event"}
        companions: list[dict[str, Any]] = []
        if part.get("category") == "Dev boards":
            # a whole board: its bindings, console and signals, and the LEDs, buttons and console monitor wired
            # to them (placed next to it by the Lab)
            from ..devboards import board as devboard, instantiate as devboard_instantiate
            board_signals, companions = devboard_instantiate(devboard(part_id), node_id, spec)
            new_signals.update(board_signals)
        if part.get("made") == "mechanism":      # it is seen in the 3-D view as well: a body that follows its pins
            companions.append(_mechanism_body(part, node_id, options["outputs"], root))
            from .systemparts import settle
            settle({"signals": new_signals, "root": str(root)}, {node_id: {"spec": spec}})
        elif (looks := partlooks.moving(part)) and options.get("backend") == "python":
            companions.append(_mechanism_body({**part, "body": looks}, node_id, options["outputs"], root))
        if part.get("made") == "detector":       # what it sees, on a screen that is already wired
            view = instantiate_part(next(p for p in setup_parts() if p["id"] == "camera_view"), f"{node_id}_view", root)["node"]
            companions.append({**view, "ports": [{**view["ports"][0], "signal": f"{node_id}.image"}], "dx": 330, "dy": 130})
        if own:
            options["made"] = own
        node["section"] = "instances"
        node["spec"] = spec
        node["domain"] = spec["domain"]
        known = {**(signals or {}), **new_signals}
        node["ports"] = instance_ports(spec, root, known, [])
        if companions:
            return {"node": node, "signals": new_signals, "companions": companions}
    else:
        node["settings"] = copy.deepcopy(part.get("settings", {}))
        if own:
            node["made"] = own
        node["ports"] = [dict(port, signal=None) for port in part["ports"]]
        if part["kind"] == "source":
            name = f"{node_id}.value"
            node["ports"][0]["signal"] = name
            settings = node["settings"]
            new_signals[name] = {"domain": "environment", "unit": settings.get("unit", ""),
                                 "initial": float(settings.get("value", 0.0))}
    return {"node": node, "signals": new_signals}


