"""A netlist becomes a SPICE circuit: values, node names, models, and answers from ngspice."""
import pytest

from embeddyn.mechatronics.importer.kicad_netlist import Component, Net, Netlist, Node
from embeddyn.mechatronics.importer.spice_deck import SpiceDeck, SpiceError, value


@pytest.mark.parametrize("text, kind, number", [
    ("10KOhm", "R", 1e4), ("1MEG", "R", 1e6), ("1M", "R", 1e6), ("5m", "R", 5e-3), ("0Ohm", "R", 0), ("4k7", "R", 4700), ("0R1", "R", .1),
    ("2.2pF", "C", 2.2e-12), ("10uF", "C", 1e-5), ("4,7nF", "C", 4.7e-9), ("2n2", "C", 2.2e-9), ("100 nF 50V", "C", 1e-7), ("3u", "L", 3e-6)])
def test_values_as_drawings_write_them(text, kind, number):
    assert value(text, kind) == pytest.approx(number)


def test_a_part_number_is_not_a_value():
    with pytest.raises(SpiceError):
        value("BLM15HD182SH1D")


def divider(tmp_path, *more):
    def net(name, *pins):
        return Net(name=name, nodes=[Node(*p.split(".")) for p in pins])
    parts = {ref: Component(ref=ref, value=text) for ref, text in (("R1", "1KOhm"), ("R2", "3KOhm"), ("C1", "1uF"), *more)}
    return Netlist(tmp_path / "divider.net", parts, [net("+5V", "R1.1"), net("-5V"), net("OUT", "R1.2", "R2.1", "C1.1", *(f"{r}.1" for r, _ in more)),
                                                     net("GND", "R2.2", "C1.2", *(f"{r}.2" for r, _ in more))])


def test_names_and_missing_models(tmp_path):
    deck = SpiceDeck(divider(tmp_path, ("U1", "ACME1")))
    assert [deck.node(n) for n in ("+5V", "-5V", "GND")] == ["p5v", "m5v", "0"]
    with pytest.raises(SpiceError, match="U1"):
        deck.lines()
    with pytest.raises(SpiceError, match="ports"):
        deck.model("U1", ".subckt load a b\nR1 a b 1k\n.ends", {"a": "1"})
    deck.leave_out("U1")
    assert "R1 p5v out 1000" in deck.lines()


def test_ngspice_answers(tmp_path):
    from embeddyn.mechatronics.adapters.ngspice_shared import NgspiceError, find_library
    try:
        find_library()
    except NgspiceError as error:
        pytest.skip(str(error))
    deck = SpiceDeck(divider(tmp_path, ("U1", "ACME1")))
    deck.model("U1", ".subckt load a b\nR1 a b 750\n.ends", {"a": "1", "b": "2"})
    out = deck.run(["Vs p5v 0 5", ".op"], {"out": "v(out)", "ma": "-i(vs)*1000"})
    assert out["out"][-1] == pytest.approx(1.875) and out["ma"][-1] == pytest.approx(3.125)
    ac = deck.run(["Vs p5v 0 dc 0 ac 1", ".ac dec 10 1 1meg"], {"gain": "mag(v(out))"})["gain"]
    assert ac[0] == pytest.approx(.375, rel=1e-3) and ac[-1] < 1e-3
