# GDB for dsPIC30F/33F (pic30-elf)

`build.sh` builds `pic30-elf-gdb`, `pic30-elf-objdump`, `pic30-elf-nm` (and the
other binutils) from upstream binutils-gdb plus the patches in
`externals/patches/binutils-gdb`:

| Patch | What it does |
|---|---|
| 0001 bfd | Reads XC16 `-omf=elf` files. Program sections and symbols move to `0x01000000 + 2 * PC`; debug sections lose their padding bytes; the entry point is mapped too. |
| 0002 opcodes | dsPIC30F/33F disassembler. It matches `xc16-objdump` on 1.08 million instruction words, except CALL/GOTO Wn, where it follows the Microchip manual. |
| 0003 gdb | The `pic30` architecture: 28 registers, DWARF PC-unit mapping, a prologue unwinder (the XC16 CFI is unusable), and BREAK software breakpoints. |
| 0004 gdb/remote | Fixes a GDB assertion when a stub answers `monitor` with an error. |
| 0005 gdb/dwarf2 | Fixes missing line information: XC16's empty `.debug_aranges` hid the compile units' address ranges. |

```bash
tools/gdb-dspic/build.sh /dev/shm/gdb-dspic
```

Hosts:

- **Linux**: a C/C++ compiler, make, bison, flex, texinfo is not needed;
  `libgmp-dev`, `libmpfr-dev` (or the shim below), `libexpat1-dev`.
- **macOS**: Xcode command-line tools and `brew install gmp mpfr expat bison`;
  the script picks up Homebrew's gmp and mpfr.
- **Windows**: run the script in an MSYS2 UCRT64 shell after
  `pacman -S --needed base-devel git mingw-w64-ucrt-x86_64-toolchain mingw-w64-ucrt-x86_64-gmp mingw-w64-ucrt-x86_64-mpfr mingw-w64-ucrt-x86_64-expat`.
  The result is a native `pic30-elf-gdb.exe`.

Set `BINUTILS_GDB_REPO=/path/to/binutils-gdb` to borrow objects from a local
clone instead of cloning from sourceware. A host without `libmpfr-dev` but with
`libmpfr.so.6` uses the declaration shim in `mpfr-shim/`.

## Addresses

The same convention is used by BFD, GDB, the Renode `dspic33` core and the
OpenOCD `mchp_ri4` dsPIC30F layer:

- Data memory (SFRs, RAM): `0x0000`–`0xffff` as is (`p &counter` gives `0x850`).
- Program memory: `0x01000000 + 2 * PC`. Each instruction word takes 4 bytes
  (3 instruction bytes and a zero phantom byte), so `x/4i $pc` and
  `x/4xw 0x01000200` work as on other targets.
- `$pc` is that program address; `$isapc` is the raw PC (PC units).

## Registers

`w0`–`w15`, `pc`, `sr`, `tblpag`, `psvpag`, `rcount`, `dcount`, `corcon`,
`disicnt`, `splim`, `intcon1`, `isapc`, `modcon`. That is the order and size of
the `g` packet: 16-bit registers, except `pc` and `isapc`, which are 32-bit.

## Debugging

- Hardware: a PICkit 4 through OpenOCD. See
  `externals/openocd/docs/development/dspic30_debug.md`.
- Simulation: Renode, using `machine StartGdbServer 3333 true` after the
  platform and the firmware are loaded.

Both work from VS Code with cortex-debug. See
`externals/openocd/examples/microchip/dspic30f5011-cortex-debug.launch.json`.
