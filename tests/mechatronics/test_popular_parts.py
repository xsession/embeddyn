"""The ranked list of popular parts and how a row's status is found."""
from __future__ import annotations

from collections import Counter

from embeddyn.mechatronics import popular_parts


def test_the_list() -> None:
    rows = popular_parts.rows()
    assert Counter(row["category"] for row in rows) == {"mcu": 300, "sensor": 350, "display": 150, "actuator": 200}
    assert [row["overall"] for row in rows] == list(range(1, 1001))
    for category in popular_parts.CATEGORIES:
        ranks = [row["rank"] for row in rows if row["category"] == category]
        assert sorted(ranks) == list(range(1, len(ranks) + 1))
    assert {row["status"] for row in rows} <= {"supported", "relative", "unfinished", "in tree", "missing"}


def test_status_of_chips() -> None:
    files = {"stm32f103": ("cpus/st/stm32f103", False), "esp32": ("cpus/espressif/esp32", False),
             "atmega16": ("cpus/microchip/atmega16", False), "dspic33ck256mp508": ("cpus/microchip/dspic33ck256mp508", True)}
    def mcu(part: str) -> tuple[str, str | None]:
        return popular_parts.status({"category": "mcu", "part": part}, {}, files)
    assert mcu("STM32F103C8T6") == ("supported", "cpus/st/stm32f103")
    assert mcu("ESP32-S3")[0] == "missing"                 # another die, not the ESP32
    assert mcu("ATmega168")[0] == "missing"
    assert mcu("dsPIC33CK256MP508") == ("unfinished", "cpus/microchip/dspic33ck256mp508")


def test_status_of_parts() -> None:
    names = {"bme280": "sensor BME280", "pn532": "Miscellaneous.PN532"}
    def part(name: str, supported_by: str | None = None) -> str:
        return popular_parts.status({"category": "sensor", "part": name, "supported_by": supported_by}, names, {})[0]
    assert part("BME280") == "supported"
    assert part("PN532") == "in tree"
    assert part("DHT22", "DHT") == "supported"
    assert part("MAX6675") == "missing"


def test_doc_is_current() -> None:
    assert popular_parts.DOC.read_text(encoding="utf-8") == popular_parts.doc()
