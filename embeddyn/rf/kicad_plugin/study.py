"""KiCad action: the selected copper goes to the Lab for a field study."""
import copper
import lab
from urllib.parse import quote


def main() -> str:
    board = lab.board()
    items = list(board.get_selection())
    if not items:
        raise lab.LabError("Select the tracks to study first, with the pads at their ends: selected pads become the ports. "
                           "Resistors, coils and capacitors that are selected are taken as parts.")
    data = copper.read(board, items)
    url = lab.find()
    made = lab.call(url, "rfkicad/study", data)
    lab.show(url, f"rf=field&design={quote(made['design'])}&study={quote(made['study'])}")
    return "\n".join([f"{made['design']} is ready in the embeddyn Lab, with {made['ports']} port{'s' if made['ports'] != 1 else ''}.", *made["notes"]])


if __name__ == "__main__":
    lab.run(main)
