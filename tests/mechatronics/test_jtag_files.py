"""Reading .mcs files (embeddyn.mechatronics.jtag), without tools."""

import pytest

from embeddyn.mechatronics import jtag


def test_intel_hex_with_an_upper_address_and_a_gap():
    data = jtag.intel_hex(":020000040000FA\n:02000000AA99BB\n:01000400556 6\n".replace("6 6", "A6") + ":020000040001F9\n:0100000001FE\n:00000001FF\n")
    assert data[:5] == b"\xaa\x99\xff\xff\x55" and len(data) == 0x10001 and data[0x10000] == 1


@pytest.mark.parametrize("text", [":02000000AA99BC\n:00000001FF\n", "no hex\n", ":02000000AA99BB\n"])
def test_a_damaged_file_is_refused(text):
    with pytest.raises(jtag.ProgramError):
        jtag.intel_hex(text)


def test_the_file_type_decides_the_route(tmp_path):
    (tmp_path / "a.bin").write_bytes(b"")
    (tmp_path / "a.mcs").write_text(":00000001FF\n")
    with pytest.raises(jtag.ProgramError, match="nothing else says"):
        jtag.program(tmp_path / "a.bin", "xc6slx9tqg144")
    with pytest.raises(jtag.ProgramError, match="name the flash"):
        jtag.program(tmp_path / "a.mcs", "xc6slx9tqg144")
