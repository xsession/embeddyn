"""KiCad action: the whole board goes to the Lab, which works out impedances, lengths, coupling and the supplies."""
import copper
import lab


def main() -> str:
    data = copper.whole(lab.board())
    url = lab.find()
    got = lab.call(url, "rfboard/act", {**data, "what": "receive"})
    lab.show(url, "rf=board&board=live")
    return "\n".join([f"{got['name']} is in the embeddyn Lab, with {got['nets']} nets.", *got["notes"]])


if __name__ == "__main__":
    lab.run(main)
