"""KiCad action: opens the RF design page of the Lab at its layout."""
import lab


def main() -> None:
    lab.show(lab.find(), "rf=design&tab=layout")


if __name__ == "__main__":
    lab.run(main)
