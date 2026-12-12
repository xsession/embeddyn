# GDB for dsPIC30F/33F and TI C28x

Neither Microchip nor TI ships a GDB for these cores.  `build.sh` builds one,
with the matching binutils, from upstream binutils-gdb plus the patches in
`externals/patches/binutils-gdb`, so debugging needs no MPLAB X, XC16, CCS or
TI emulation DLLs (the compilers still build the firmware):

| Target | Tools | Core |
|---|---|---|
| `pic30-elf` | `pic30-elf-gdb`, `-objdump`, `-nm`, ... | dsPIC30F/33F, XC16 `-omf=elf` files |
| `c28x-elf` | `c28x-elf-gdb`, `-objdump`, `-nm`, ... | TI TMS320C28x (C2000), ELF from `c28x_coff_to_elf.py` |
| `avr` | `avr-gdb`, `-objdump`, `-nm`, ... | Microchip/Atmel AVR 8-bit (ATmega); upstream GDB, no patches |

| Patch | What it does |
|---|---|
| 0001 bfd | Reads XC16 `-omf=elf` files. Program sections and symbols move to `0x01000000 + 2 * PC`; debug sections lose their padding bytes; the entry point is mapped too. |
| 0002 opcodes | dsPIC30F/33F disassembler. It matches `xc16-objdump` on 1.08 million instruction words, except CALL/GOTO Wn, where it follows the Microchip manual. |
| 0003 gdb | The `pic30` architecture: 28 registers, DWARF PC-unit mapping, a prologue unwinder (the XC16 CFI is unusable), and BREAK software breakpoints. |
| 0004 gdb/remote | Fixes a GDB assertion when a stub answers `monitor` with an error. |
| 0005 gdb/dwarf2 | Fixes missing line information: XC16's empty `.debug_aranges` hid the compile units' address ranges. |
| 0006 gdb/dwarf2 | Widens XC16 compile-unit bounds to their functions (interrupt handlers live outside `.text`). |
| 0007 bfd | The `c28x` architecture and an ELF vector for `EM_TI_C2000`. |
| 0008 opcodes | C28x disassembler; branch targets as byte addresses. |
| 0009 gdb | The `c28x` architecture: byte addresses (2 x word address), 30 registers, TI DWARF register numbers, CFI and fallback unwinders, ESTOP0 breakpoints. |

```bash
tools/gdb-mcu/build.sh /dev/shm/gdb-mcu
```

Hosts:

- **Linux**: a C/C++ compiler, make, bison, flex, texinfo is not needed;
  `libgmp-dev`, `libmpfr-dev` (or the shim below), `libexpat1-dev`.
- **macOS**: Xcode command-line tools and `brew install gmp mpfr expat bison`;
  the script picks up Homebrew's gmp and mpfr.
- **Windows**: run the script in an MSYS2 UCRT64 shell after
  `pacman -S --needed base-devel git mingw-w64-ucrt-x86_64-toolchain mingw-w64-ucrt-x86_64-gmp mingw-w64-ucrt-x86_64-mpfr mingw-w64-ucrt-x86_64-expat`.
  The results are native `pic30-elf-gdb.exe` and `c28x-elf-gdb.exe`.

`TARGETS=pic30-elf` (or `c28x-elf`) builds only one target; `TARGETS=avr` builds avr-gdb, which is not in the
default list.  Set
`BINUTILS_GDB_REPO=/path/to/binutils-gdb` to borrow objects from a local
clone instead of cloning from sourceware. A host without `libmpfr-dev` but with
`libmpfr.so.6` uses the declaration shim in `mpfr-shim/`.

## dsPIC addresses

The same convention is used by BFD, GDB, the Renode `dspic33` core and the
OpenOCD `mchp_ri4` dsPIC30F layer:

- Data memory (SFRs, RAM): `0x0000`–`0xffff` as is (`p &counter` gives `0x850`).
- Program memory: `0x01000000 + 2 * PC`. Each instruction word takes 4 bytes
  (3 instruction bytes and a zero phantom byte), so `x/4i $pc` and
  `x/4xw 0x01000200` work as on other targets.
- `$pc` is that program address; `$isapc` is the raw PC (PC units).

## dsPIC registers

`w0`–`w15`, `pc`, `sr`, `tblpag`, `psvpag`, `rcount`, `dcount`, `corcon`,
`disicnt`, `splim`, `intcon1`, `isapc`, `modcon`. That is the order and size of
the `g` packet: 16-bit registers, except `pc` and `isapc`, which are 32-bit.

## dsPIC debugging

- Hardware: a PICkit 4 through OpenOCD. See
  `externals/openocd/docs/development/dspic30_debug.md`.
- Simulation: Renode, using `machine StartGdbServer 3333 true` after the
  platform and the firmware are loaded.

Both work from VS Code with cortex-debug. See
`externals/openocd/examples/microchip/dspic30f5011-cortex-debug.launch.json`.

In cortex-debug set `"gdbPath"` to `pic30-elf-gdb` and `"toolchainPrefix":
"pic30-elf"` (with the install directory in `"armToolchainPath"`), so the
symbol and disassembly tools are these too, not XC16's.

## C28x

- Addresses are bytes: byte address = 2 x C28x word address, as on Renode's
  C2000 bus.  Pointers in target memory stay word addresses; GDB doubles them.
- Convert the TI COFF `.out` with
  `externals/openocd/contrib/c28x_c2prog_interop/scripts/c28x_coff_to_elf.py`
  (needs the TI C2000 code generation tools for `ofd2000`/`nm2000`).
- Hardware: OpenOCD's C28x target and the RSP proxy with `--profile c28x`;
  simulation: Renode's F28069 GDB server.  Both work from cortex-debug with
  `"gdbPath": "c28x-elf-gdb"`; see
  `externals/openocd/docs/targets/ti_c2000_support.md` ("Native C28x GDB").

## AVR

`TARGETS=avr` builds an upstream avr-gdb (GDB 15). It debugs ATmega firmware in Renode
(`machine StartGdbServer 3333 true`, see `examples/avr/README.md`) and against hardware debug servers
(dw-gdbserver/pyavrocd, AVaRICE; not hardware-verified). Older avr-gdb builds such as the Arduino toolchain's 7.8
stop with an internal error on `continue` against Renode, which offers reverse execution.
Adding `--enable-sim` to the configure line gives `target sim`, GDB's own AVR simulator, which Renode's
`tools/avr/compare_sim.py` uses as an instruction-level oracle.
