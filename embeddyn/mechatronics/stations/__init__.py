"""Boards and tools that are plugged into another computer of the same private network (VPN), used from here.

* :mod:`agent`   runs on the other computer. One file, only Python's own library: the Lab can send it there over SSH, or it is a
  service (``embeddyn station serve``) that listens on the address of the VPN alone,
* :mod:`client`  the stations this computer knows, and the ways to what they have,
* :mod:`protocol_station`  ``station://lab/usb:066AFF53`` for pyserial, so a serial port there is used as one here.
"""
