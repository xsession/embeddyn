# Firmware reverse engineering

The analyzer works entirely on local files or content-addressed assets.

## Supported containers

- ELF
- Intel HEX
- UF2
- Motorola S-record detection
- PE detection
- raw binary

## ELF output

When `pyelftools` is installed, reports include headers, entry point, architecture, endianness, sections, segments and symbols. Executable sections can be disassembled with Capstone using the supplied architecture hint.

## Raw image output

Raw images include entropy, byte histogram, strings, hex preview, ARM or AVR vector heuristics, and optional Capstone disassembly. The analyzer does not infer a load address automatically; supply architecture and platform context when interpreting addresses.

## DSP56300 code (DSP56303, DSP56362, DSP56367, ...)

Capstone has no Motorola/NXP DSP56300 support, so `embeddyn.local.dsp56300` brings its own tools:

- `isa`: a decoder built from the same instruction pattern table as embeddyn's DSP56300 core (DSP56300 Family
  Manual, appendix A). Operands are typed slots (immediate, data/IO address, program address, PC-relative,
  loop end, displacement), so listings can put labels in place of addresses.
- `asm`: the exact inverse of the decoder. Every encoding is indexed by its operand template (built once, about
  10 s, cached in `~/.cache/embeddyn`), so a printed line assembles back to the same words. Source files use
  `org space:addr`, `dc`, `ds`, `equ`, labels at column 0 and `+`/`-` expressions.
- `listing`: traces code from entry points over the memory blocks the core fetches from (blocks of X/Y that an
  external memory window also maps into P count as program memory), follows branch/call/loop targets and
  function pointers (immediates and data-table words that point just behind a `jmp`/`bra`/`rts`/`rti`, plus
  caller-supplied rules), and writes one source per block. Each instruction is assembled back while it is
  written; an alias encoding (two encodings with the same text, e.g. `movec` between two control registers) is
  kept as `dc` with the instruction in a comment, so the listing always rebuilds bit-exactly.
- `cgen`: translates the assembly to C17 that runs on the host, one function per routine, with a small runtime
  (memory, ESAI, timers, HDI08 data path, interrupts, and an interpreter for debug/trap/stop-type instructions and for
  code the program patches or copies at run time). It is translated assembly, not recovered source. Compiled with
  `-DDSP_CHECK`, the runtime compares every instruction with the interpreter: `m->check = 1` during a run, or
  `dsp_fuzz()` for every translated instruction from random states.

```
python -m embeddyn.local.dsp56300 disasm image.bin --base '$100'
python -m embeddyn.local.dsp56300 listing image.bin image.asm --base '$0' --entry '$0'
python -m embeddyn.local.dsp56300 asm image.asm -o rebuilt      # rebuilt_p_000000.bin per org block
python -m embeddyn.local.dsp56300 cgen image.asm -o c_out --start '$100'   # c_out/generated, c_out/runtime
```

Images are 24-bit words of three big-endian bytes (`--le` for little-endian). Code reached only through computed
addresses stays `dc` until a rule or an entry point covers it; addresses the tracer did not recognise as code
pointers stay numbers, so moving code is safe only where labels cover every reference.

## Triage findings

The report highlights plaintext credentials/tokens, private-key markers, unencrypted protocols, debug strings and high-entropy regions. These are heuristics, not proof of a vulnerability or encryption.

## Emulation-assisted analysis

Upload firmware plus a Renode `.repl` or `.resc`, then start a Renode session. For hardware-backed work, start OpenOCD from a local configuration and connect a separately launched debugger. All process output is logged, and specially formatted firmware telemetry appears in the live plot UI.

Custom process execution is intentionally available for local reverse-engineering tools. Keep the server localhost-only unless a bearer token and trusted network boundary are in place.
