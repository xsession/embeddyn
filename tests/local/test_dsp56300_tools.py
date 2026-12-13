"""DSP56300 decoder/assembler round trip and the listing writer."""
import random

import pytest

from embeddyn.local.dsp56300 import asm, isa, listing


@pytest.fixture(scope="module")
def index():
    return asm.index()          # built once (~10 s), then cached under ~/.cache/embeddyn


def test_known_encodings():
    cases = {
        (0x08F4BB, 0x012842): "movep #>$12842,x:<<$fffffb",
        (0x064790, 0x000004): "dor #<$47,$11a",          # at $115: loop end = pc + ext + 1
        (0x0CC300, 0x000000): "brclr #$0,x:<<$ffffc3,$12a",
        (0x0C1E99, None): "lsl #$c,b",
        (0x021195, None): "move x:(r1+<$4),x1",
        (0x5FE5E2, None): "mac x1,y0,a y:(r5),b",
    }
    pcs = {0x064790: 0x115, 0x0CC300: 0x12A}
    for (w0, w1), text in cases.items():
        ins = isa.decode(w0, w1)
        assert isa.render(ins, pcs.get(w0, 0)) == text


def test_random_words_round_trip(index):
    rnd = random.Random(56300)
    words = [rnd.getrandbits(24) for _ in range(20000)] + [rnd.getrandbits(20) for _ in range(20000)]
    checked = 0
    for w0 in words:
        w1 = rnd.getrandbits(24)
        ins = isa.decode(w0, w1)
        if ins is None:
            continue
        text = isa.render(ins, 0x1000)
        try:
            got = asm.assemble_line(text, 0x1000)
        except asm.AsmError:
            continue                                # e.g. an operand the assembler places in another alias
        want = [w0, w1][:ins.size]
        if got != want:
            # aliases: another encoding of the same text; it must decode to the same text
            alt = isa.decode(got[0], got[1] if len(got) > 1 else None)
            assert isa.render(alt, 0x1000) == text
        checked += 1
    assert checked > 30000


def test_source_with_labels(index):
    src = """
count   equ     3
        org     p:$100
start:  move    #>table,r0
        do      #<count,done
        move    x:(r0)+,a
        jsr     <sub
done:   bra     <start
sub:    rts
table:  dc      $123456,count,start
"""
    prog = asm.assemble(src)
    (b,) = prog.blocks
    assert prog.symbols["done"] == 0x106 and prog.symbols["table"] == 0x108
    assert b.words[-3:] == [0x123456, 3, 0x100]
    assert b.words[2:4] == [0x060380, 0x000105]       # DO stores the last loop address


def test_listing_reassembles(index):
    words = asm.assemble("""
        org p:0
        jmp <main
        dc $abcdef
main:   move #>handler,r1
        jsr (r1)
        rts
handler:
        bsr <main
        rts
""").blocks[0].words
    blocks = [listing.MemBlock("p", 0, words, "", True)]
    texts, an = listing.write_listing(blocks, [0])
    again = asm.assemble(texts[0]).blocks[0].words
    assert again == words
    assert "dc      $abcdef" in texts[0]
    assert len(an.labels) >= 2
