"""What a built program (PyInstaller) has to put right before it starts other programs."""
from __future__ import annotations

import os
import sys


def let_others_find_their_libraries() -> None:
    """Its starter makes the libraries it carries the first choice, and every program started from here would inherit that:
    Renode, git, KiCad or the browser of a newer Linux then meet an older libstdc++ or glib and do not start."""
    if not getattr(sys, "frozen", False):
        return
    if os.name == "nt":
        import ctypes
        os.add_dll_directory(sys._MEIPASS)                       # for this program alone; the other setting is inherited
        ctypes.WinDLL("kernel32").SetDllDirectoryW(None)
        return
    for name in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):        # the loader has read it already: this program keeps its own
        before = os.environ.pop(f"{name}_ORIG", None)
        if before:
            os.environ[name] = before
        else:
            os.environ.pop(name, None)
