# ngspice, the shared library

The circuit simulator behind the electrical parts, kept in the repository so that a checkout runs circuits without
installing anything.

| | |
|---|---|
| File | `linux-x86_64/libngspice.so.0` |
| Version | ngspice 42, unchanged from Ubuntu's package `libngspice0` 42+ds-3build1 (amd64) |
| Needs | Linux x86-64 with glibc 2.38 or newer (Ubuntu 24.04, Debian 13), `libstdc++6`, `libgomp1` |
| Licence | [COPYRIGHT](COPYRIGHT): mostly BSD-3-Clause; `src/frontend/numparam` is LGPL-2 |
| Source | <https://ngspice.sourceforge.io>; the package's source: <https://launchpad.net/ubuntu/+source/ngspice/42+ds-3build1> |

It is the **last** place that is looked at: `NGSPICE_LIBRARY`, the folder in Lab ▸ Settings ▸ Tools and an ngspice
installed on the computer come first (`find_library` in `embeddyn/mechatronics/adapters/ngspice_shared.py`). On an older
Linux it is passed over, and `sudo apt install libngspice0` gives a fitting one. Windows has its own copy, which
`packaging/install-ngspice-windows.ps1` fetches.

It comes without the XSPICE code models (`.cm` files); the parts of the Lab do not use them.

To change the version, replace the file, `COPYRIGHT` and `SHA256SUMS`, and run `tests/mechatronics/test_ngspice_shared.py`.
