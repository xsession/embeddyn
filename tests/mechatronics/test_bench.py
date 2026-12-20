"""The whole project on the breadboard bench (gui/bench.py)."""
from pathlib import Path

from embeddyn.mechatronics.gui import bench, breadboard
from embeddyn.mechatronics.gui.document import load_graph

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "mechatronics"


def _graph(name: str) -> dict:
    graph = load_graph(EXAMPLES / name)
    graph["path"] = None
    return graph


def test_circuit_project_keeps_its_netlist_and_adds_the_other_parts() -> None:
    result = bench.bench_from_graph(_graph("dc-motor-full.yaml"), fresh=True)
    board = result["board"]
    modules = {p["node"]: p for p in board["parts"] if p.get("bench")}
    assert set(modules) == {"firmware", "mechanical"}
    assert modules["firmware"]["type"] == "board"
    assert all(p["pins"] for p in modules.values())
    # schematic wires and the circuit's inputs become bench jumpers
    assert any(w["a"].startswith("m:mechanical:") and w["b"].startswith("m:firmware:") for w in board["wires"])
    assert any(w.get("bench") and not w["b"].startswith("m:") for w in board["wires"])
    # the netlist and its check are those of the circuit alone
    alone = breadboard.load_board(Path(result["path"]))
    assert breadboard.export_netlist(board, result["netlist"]) == breadboard.export_netlist(alone, result["netlist"])
    assert breadboard.check_board(board)["ok"]


def test_project_without_a_circuit_gets_an_empty_board_with_modules() -> None:
    result = bench.bench_from_graph(_graph("ek-lm3s2965.yaml"), fresh=True)
    board = result["board"]
    assert result["path"] is None and result["netlist"] == ""
    graph = _graph("ek-lm3s2965.yaml")
    assert len([p for p in board["parts"] if p.get("bench")]) == len(graph["nodes"])
    boards = [p for p in board["parts"] if p.get("type") == "board"]
    assert boards and all(p["pos"][0] < 0 for p in boards)            # MCU boards stand left of the breadboard
    ends = {f"m:{p['id']}:{pin['name']}" for p in board["parts"] for pin in p["pins"]}
    assert board["wires"] and all(w["a"] in ends and w["b"] in ends for w in board["wires"])


def test_saved_bench_is_kept(tmp_path: Path) -> None:
    graph = _graph("wired-lab.yaml")
    graph["path"] = str(tmp_path / "lab.yaml")
    made = bench.bench_from_graph(graph)
    assert made["saved"] is False
    made["board"]["parts"][0]["pos"] = [99.0, 1.0]
    sidecar = bench.save_bench(graph["path"], made["board"])
    assert sidecar.name == "lab.bench.yaml"
    again = bench.bench_from_graph(graph)
    assert again["saved"] and again["board"]["parts"][0]["pos"] == [99.0, 1.0]
    assert bench.bench_from_graph(graph, fresh=True)["board"]["parts"][0]["pos"] != [99.0, 1.0]
