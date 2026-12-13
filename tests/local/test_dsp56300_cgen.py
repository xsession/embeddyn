"""DSP56300 assembly to C: the translation behaves like the interpreter."""
import random
import shutil
import subprocess

import pytest

from embeddyn.local.dsp56300 import asm, cgen, ctrans, isa
from embeddyn.local.dsp56300.__main__ import main as cli

CC = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
needs_cc = pytest.mark.skipif(CC is None, reason="no C compiler")

FUZZ_MAIN = """
#include <stdio.h>
#include <stdlib.h>
#include "dsp_machine.h"
#include "t_code.h"
int main(void)
{
    dsp_machine *m = dsp_machine_new();
    m->checked_at = calloc(1u << 21, 1);
    dsp_load(m, t_image, t_image_count);
    dsp_set_code(m, t_functions, t_function_count);
    dsp_fuzz(m, t_loop_ends, t_loop_end_count, 60, 7);
    size_t n = 0;
    for(uint32_t a = 0; a < 1u << 24; a++) n += (m->checked_at[a >> 3] >> (a & 7)) & 1;
    printf("%zu %llu\\n", n, (unsigned long long)m->mismatches);
    return 0;
}
"""
RUN_MAIN = """
#include <stdio.h>
#include "dsp_machine.h"
#include "t_code.h"
int main(void)
{
    dsp_machine *m = dsp_machine_new();
    dsp_load(m, t_image, t_image_count);
    dsp_set_code(m, t_functions, t_function_count);
    m->s.pc = t_start;
    dsp_run(m, 2000);
    printf("%06x %06x %06x %llu\\n", m->xram[0x10], m->xram[0x11], m->s.pc, (unsigned long long)m->interpreted);
    return 0;
}
"""


def build(out, main_text, *flags):
    (out / "main.c").write_text(main_text)
    exe = out / "prog"
    srcs = [*sorted((out / "generated").glob("*.c")), *sorted((out / "runtime").glob("*.c")), out / "main.c"]
    subprocess.run([CC, "-std=c17", "-O1", *flags, f"-I{out / 'runtime'}", f"-I{out / 'generated'}", "-o", str(exe),
                    *map(str, srcs)], check=True, capture_output=True, text=True)
    return exe


def random_program(n, seed):
    """Random instructions that the assembler reproduces, over all the pattern table and the parallel set."""
    rnd = random.Random(seed)
    lines, words, pc = ["        org     p:$100"], 0, 0x100
    np_patterns = [e[2] for e in isa.NP]
    while len(lines) < n:
        if rnd.random() < 0.6:
            w0 = int("".join(c if c in "01" else rnd.choice("01") for c in rnd.choice(np_patterns)), 2)
        else:
            w0 = rnd.getrandbits(24)
        w1 = rnd.getrandbits(24)
        ins = isa.decode(w0, w1)
        if ins is None:
            continue
        ws = [w0, w1][:ins.size]
        text = isa.render(ins, pc)
        try:
            if list(asm.assemble_line(text, pc)) != ws:
                continue
        except asm.AsmError:
            continue
        lines.append("        " + text)
        words += ctrans.translate(pc, ws, ins.mnemonic) is not None
        pc += len(ws)
    return "\n".join(lines) + "\n", words


@needs_cc
def test_random_instructions_match_the_interpreter(tmp_path):
    text, native = random_program(4000, 56367)
    src = tmp_path / "t.asm"
    src.write_text(text)
    stats = cgen.generate([src], tmp_path / "c", "t")
    assert stats["native"] > 3000
    exe = build(tmp_path / "c", FUZZ_MAIN, "-DDSP_CHECK")
    r = subprocess.run([str(exe)], capture_output=True, text=True, check=True)
    covered, mismatches = map(int, r.stdout.split())
    assert mismatches == 0, r.stderr[:2000]
    assert covered == stats["native"]


@needs_cc
def test_program_with_loop_call_and_patched_code(tmp_path):
    src = tmp_path / "t.asm"
    src.write_text("""
        org     p:$100
start:  clr     a
        move    #>$000003,x0
        do      #<$5,loop_end
        add     x0,a
loop_end:
        move    a1,x:<$10
        jsr     >sub_one
        jmp     >idle
sub_one: move    #>$240900,y1
        movem   y1,p:>patch
patch:  nop                             ; becomes "move #<$9,x0" at run time
        move    x0,x:<$11
        rts
idle:   jmp     >idle
""")
    assert cli(["cgen", str(src), "-o", str(tmp_path / "c"), "--prefix", "t", "--start", "$100"]) == 0
    exe = build(tmp_path / "c", RUN_MAIN)
    out = subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout.split()
    assert out[0] == "00000f"                       # 5 x 3
    assert out[1] == "090000"                       # the patched word ran (move #<$9,x0)
    assert int(out[3]) == 1                         # only that one was interpreted


def test_debug_and_trap_stay_with_the_interpreter():
    for word in (0x000200, 0x000006, 0x000005, 0x000086, 0x000087):
        assert ctrans.translate(0x100, [word]) is None
    assert ctrans.translate(0x100, [0x5FE5E2]).body[-1] == "B = word(t0);"
