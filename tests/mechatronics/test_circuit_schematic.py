"""The circuit schematic and the breadboard are one circuit (gui/circuit.py)."""
import random
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import breadboard, circuit

CIRCUITS = sorted((Path(__file__).parents[2] / "examples/mechatronics/circuits").glob("*.cir"))


def pins(board):
    return [f"{p['id']}|{pin['name']}" for p in board["parts"] for pin in p["pins"]]


def nets_of(board):
    groups, names = breadboard.board_nets(board), None
    names = breadboard.name_nets(board, groups)
    return {f"{part}|{pin}": names[group] for (part, pin), group in groups.items() if not group.startswith("open:")}


def wanted(board, nets):
    groups = {}
    for key in pins(board):
        groups.setdefault(nets.get(key) or key, set()).add(key)
    return {frozenset(g) for g in groups.values()}


@pytest.mark.parametrize("path", CIRCUITS, ids=lambda p: p.stem)
def test_nothing_drawn_differently_changes_nothing(path):
    board = breadboard.open_board(path)["board"]
    again = circuit.rewire(board, nets_of(board))
    assert circuit.partition(again) == circuit.partition(board)
    assert again["wires"] == board["wires"]
    assert [p["pins"] for p in again["parts"]] == [p["pins"] for p in board["parts"]]


@pytest.mark.parametrize("path", CIRCUITS, ids=lambda p: p.stem)
def test_the_breadboard_follows_any_wiring(path):
    board, random_ = breadboard.open_board(path)["board"], random.Random(4)
    for _ in range(25):
        nets, keys = nets_of(board), pins(board)
        for key in random_.sample(keys, min(3, len(keys))):
            action = random_.random()
            if action < 0.4:
                nets.pop(key, None)                         # a pin comes off
            elif action < 0.8:
                nets[key] = nets.get(random_.choice(keys)) or "fresh"
            else:                                           # two nets become one
                one, two = nets.get(key), nets.get(random_.choice(keys))
                nets = {k: (one if n == two and one and two else n) for k, n in nets.items()}
        board = circuit.rewire(board, nets)
        assert circuit.partition(board) == wanted(board, nets)
        holes = [pin["hole"] for p in board["parts"] if not p.get("module") for pin in p["pins"]]
        holes += [w[e] for w in board["wires"] for e in "ab" if not w[e].startswith("m:")]
        assert len(holes) == len(set(holes))                 # one leg or wire in a hole


def test_the_names_reach_the_netlist(tmp_path):
    path = tmp_path / "divider.cir"
    path.write_text("* divider\nV1 in 0 dc 5\nR1 in mid 10k\nR2 mid 0 10k\n.end\n")
    board = breadboard.open_board(path)["board"]
    nets = {k: ("half" if n == "mid" else n) for k, n in nets_of(board).items()}
    board = circuit.rewire(board, nets)
    board["drawing"] = {"parts": {"R1": {"at": [100, 40], "turn": 1}}}
    circuit.save_circuit(path, board)
    text = path.read_text()
    assert "R1 in half 10k" in text and "R2 half 0 10k" in text
    again = breadboard.open_board(path)
    assert again["check"]["ok"] and again["board"]["drawing"] == board["drawing"]


def test_a_pin_can_be_taken_off_a_full_strip():
    board = {"board": {"columns": 30}, "wires": [], "parts": [
        {"id": f"R{n}", "ref": f"R{n}", "type": "resistor", "value": "1k", "spice": {"letter": "R"},
         "pins": [{"name": "1", "hole": f"{row}5"}, {"name": "2", "hole": f"{row}{8 + n}"}]} for n, row in enumerate("abcde")]}
    nets = nets_of(board)
    nets.pop("R2|1")
    after = circuit.rewire(board, nets)
    assert circuit.partition(after) == wanted(board, nets)
