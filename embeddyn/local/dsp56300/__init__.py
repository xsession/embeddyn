"""DSP56300 family (DSP56303/56362/56367...) reverse-engineering tools.

isa      decoder: 24-bit words -> instruction templates with typed operand slots
asm      assembler, the exact inverse of the decoder (source files with org/dc/equ and labels)
listing  code tracing and reassemblable listings of memory blocks

    python -m embeddyn.local.dsp56300 disasm image.bin [--base $100]
    python -m embeddyn.local.dsp56300 listing image.bin out.asm [--base $0] [--space p] [--entry $0 ...]
    python -m embeddyn.local.dsp56300 asm source.asm [more.asm ...] -o out   (one .bin per org block)

Images are 24-bit words, three bytes each, big-endian (use --le for little-endian).
"""
