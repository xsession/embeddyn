# Install

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openFPGALoader/docs/guide/install.md. Do not edit here. -->
!!! info "This page belongs to openFPGALoader"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/guide/install.md`](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/guide/install.md). To change it, change it there.


## Packages

| Platform | Command |
|---|---|
| Debian / Ubuntu | `sudo apt install openfpgaloader` |
| Arch Linux | `sudo pacman -S openfpgaloader` |
| Fedora | `sudo dnf copr enable mobicarte/openFPGALoader && sudo dnf install openFPGALoader` |
| Guix | `guix install openfpgaloader` |
| macOS | `brew install openfpgaloader` |
| MSYS2 (Windows) | `pacman -S mingw-w64-ucrt-x86_64-openFPGALoader` |
| Windows / Linux binaries | [GitHub releases](https://github.com/xsession/openFPGALoader/releases) — CLI zip/tar/deb, Inno Setup installer, and the Control Center GUI |

## Build from source

Requires CMake, a C++ compiler, and the cable libraries (`libftdi1`,
`libusb`, `hidapi`, `zlib`):

```bash
sudo apt install git gzip libftdi1-2 libftdi1-dev libhidapi-hidraw0 \
  libhidapi-dev libudev-dev zlib1g-dev cmake pkg-config make g++

git clone https://github.com/xsession/openFPGALoader
cd openFPGALoader
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel
sudo cmake --install build    # prefix defaults to /usr/local
```

Useful CMake switches:

| Option | Effect |
|---|---|
| `-DBUILD_STATIC=ON` | statically link dependencies |
| `-DENABLE_UDEV=OFF` | drop udev support (no `/dev` node lookup; pass `-d`) |
| `-DENABLE_CMSISDAP=OFF` | drop CMSIS-DAP (ColorLight i5/i9) support |
| `-DENABLE_LIBGPIOD=OFF` | drop Linux GPIO bitbang support |
| `-DENABLE_CABLE_ALL=OFF -DENABLE_VENDORS_ALL=OFF` | then re-enable only what you need, e.g. `-DENABLE_FTDI_BASED_CABLE=ON -DENABLE_XILINX_SUPPORT=ON` |
| `-DUSE_PKGCONFIG=OFF -DLIBUSB_LIBRARIES=… -DLIBFTDI_LIBRARIES=…` | point at libraries manually |
| `-DISE_PATH=/path/to/Xilinx/ISE` | ISE install dir, needed to remap XC2C (CoolRunner-II) bitstreams |

The full option list lives in `CMakeLists.txt`; the
[deployment internals](https://github.com/xsession/openFPGALoader/blob/c5aaf30fc02d2110fa83cc69493f588568dec0e9/docs/development/deployment/overview.md) cover the
Docker/cross-compile packaging pipelines.

## Cable permissions (Linux udev)

Converters are not accessible to normal users until udev rules are
installed. Two rule files ship at the repository root:

```bash
# recommended: plugdev group + 99-openfpgaloader.rules
sudo groupadd --system plugdev            # only if plugdev is absent
grep -w plugdev /etc/group                # verify
sudo cp 99-openfpgaloader.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
sudo usermod -a "$USER" -G plugdev

# alternative: no plugdev — use 70-openfpgaloader.rules + dialout group
sudo cp 70-openfpgaloader.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
sudo usermod -a "$USER" -G dialout
```

Then **unplug/replug the cable and log out/in** (group membership is not
live). Check with `id "$USER"` and `ls -l /dev/ttyUSB* /dev/ttyACM*`.
Guix users extend `udev-service-type` with the `openfpgaloader` package
instead.

!!! tip
    Still denied? The [permissions entry](guide-troubleshooting.md) in
    Troubleshooting covers the diagnosis steps.

## Runtime data directory

Board bitstreams, SPI-over-JTAG bridges, and XPCU firmware live in
`share/openFPGALoader` next to the installed prefix — packaged builds are
self-contained. If you run a bare binary from a custom layout, point
`OPENFPGALOADER_DATA_DIR` at that folder (see
[CLI reference](guide-cli-reference.md#environment-variables)).
