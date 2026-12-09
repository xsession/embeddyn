"""python-can backend connecting Mediso CANopen applications to Renode.

Set CANUSB_RENODE to host:port/machine/peripheral, for example
CANUSB_RENODE=127.0.0.1:21234/f28069/extcan. While it is set,
cantools.canusb.Bus transparently uses this backend, so the existing GUI code
still asks for a CANUSB adapter. Alternatively use the explicit python-can
interface name "renode".
"""

from .bus import Bus, Endpoint, ENDPOINT_ENV, configured_endpoint, parse_endpoint
from .external_control import CanFrame, ExternalControlClient, RenodeApiError

__all__ = [
    "Bus",
    "Endpoint",
    "ENDPOINT_ENV",
    "configured_endpoint",
    "parse_endpoint",
    "CanFrame",
    "ExternalControlClient",
    "RenodeApiError",
]
