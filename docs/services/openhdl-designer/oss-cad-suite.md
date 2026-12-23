# OSS CAD Suite integration

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openhdl-designer/docs/OSS_CAD_SUITE.md. Do not edit here. -->
!!! info "This page belongs to OpenHDL Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/OSS_CAD_SUITE.md`](https://github.com/xsession/openhdl-designer/blob/6a11af9067034326b89974d7e1a977947f538850/docs/OSS_CAD_SUITE.md). To change it, change it there.


OpenHDL supports OSS CAD Suite as its preferred offline FPGA toolchain provider.

## Capabilities

- Yosys and Yosys Slang synthesis
- GHDL, Icarus Verilog and Verilator simulation
- Slang SystemVerilog language services
- SBY, EQY and MCY formal/equivalence/mutation flows
- nextpnr families and device databases
- IceStorm, Trellis, Oxide and Apicula packers
- openFPGALoader, OpenOCD and DFU programming
- GTKWave and Surfer waveform viewing
- bundled Python for cocotb, Amaranth, Migen and LiteX

## Local install

Linux/macOS:

```bash
OSS_CAD_SUITE_VERSION=2026-07-15 pnpm toolchain:install
source scripts/openhdl-env.sh
pnpm dev
```

Windows PowerShell:

```powershell
$env:OSS_CAD_SUITE_VERSION='2026-07-15'
.\scripts\install-oss-cad-suite.ps1
.\scripts\openhdl-env.ps1
pnpm dev
```

Use `latest` instead of a date for a moving nightly, but pin a date for reproducible production builds.

## Detection API

`GET /api/toolchains/oss-cad-suite` returns the provider root, activation file and every recognized executable with its resolved path and version.

## Docker

The Docker image downloads a pinned OSS CAD Suite archive in a dedicated build stage. Override it with:

```bash
docker compose build --build-arg OSS_CAD_SUITE_VERSION=2026-07-15
```

USB programming requires passing the programmer device into the container. On Linux, add the relevant `/dev/bus/usb` device or use a narrow udev/device mapping rather than privileged mode.
