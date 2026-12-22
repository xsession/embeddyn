"""Published limit lines, and a measured trace held against them."""

import pytest

from embeddyn.rf import RFAnalysisError, analyze_spectrum, load_spectrum_csv
from embeddyn.rf.analysis import _interpolate_limit
from embeddyn.rf.limits import LIMITS, describe


def at(line, mhz):
    points = LIMITS[line]["points"]
    return _interpolate_limit(mhz * 1e6, points, points[0]["unit"])


def test_the_lines_have_the_values_of_the_rule():
    assert [at("fcc-b-conducted-qp", f) for f in (0.15, 0.5, 1, 5, 10, 30)] == [66, 56, 56, 56, 60, 60]
    assert at("fcc-b-conducted-qp", 0.2739) == pytest.approx(61, abs=0.01)                # half way on the log scale
    assert [at("fcc-a-conducted-avg", f) for f in (0.2, 0.5, 20)] == [66, 60, 60]
    assert [at("fcc-b-radiated-3m", f) for f in (50, 88, 100, 500, 980)] == [40.0, 40.0, 43.52, 46.02, 53.98]
    assert at("fcc-b-conducted-qp", 0.1) is None and at("fcc-b-conducted-qp", 31) is None
    assert all(line["source"] and line["detector"] and line["setup"] for line in describe())


def write(tmp_path, text):
    path = tmp_path / "trace.csv"
    path.write_text(text, encoding="utf-8")
    return path


def test_an_analyzer_file_with_a_preamble_and_its_units(tmp_path):
    rows = "".join(f"{0.15 + k * 0.5:.2f},{-80 if k != 4 else -40}\n" for k in range(60))
    path = write(tmp_path, "Instrument,DSA815\nRBW,9 kHz\nTrace 1\nFrequency [MHz],Level [dBm]\n" + rows)
    spectrum = load_spectrum_csv(path, correction_db=10)
    report = analyze_spectrum(spectrum, limit_mask=LIMITS["fcc-b-conducted-avg"]["points"], correction_db=10)
    # -40 dBm is 67 dBuV in 50 ohm, 77 with the correction, 31 over the 46 dBuV line
    assert report["worst"]["frequency_hz"] == pytest.approx(2.15e6) and report["worst"]["margin_db"] == pytest.approx(-30.99, abs=0.01)
    assert report["points_over"] == 1 and report["peaks"][0]["frequency_hz"] == pytest.approx(2.15e6)
    assert "+10 dB" in report["warnings"][0]


def test_decimal_commas_and_a_field_strength(tmp_path):
    path = write(tmp_path, "Frequenz/MHz;Pegel/dBµV/m\n" + "".join(f"{30 + 10 * k},0;{35 if k else 41},5\n" for k in range(20)))
    report = analyze_spectrum(load_spectrum_csv(path), limit_mask=LIMITS["fcc-b-radiated-3m"]["points"])
    assert report["unit"] == "dBuV/m" and report["worst"]["margin_db"] == pytest.approx(-1.5)
    assert any("covers 30 to 220 MHz" in w for w in report["warnings"])
    with pytest.raises(RFAnalysisError, match="field strength"):
        analyze_spectrum(load_spectrum_csv(path), limit_mask=LIMITS["fcc-b-conducted-qp"]["points"])


def test_what_cannot_be_compared_is_refused(tmp_path):
    plain = write(tmp_path, "".join(f"{1e6 * k},{-50}\n" for k in range(1, 20)))
    with pytest.raises(RFAnalysisError, match="does not name the unit"):
        load_spectrum_csv(plain)
    with pytest.raises(RFAnalysisError, match="antenna"):
        analyze_spectrum(load_spectrum_csv(plain, level_unit="dBm"), limit_mask=LIMITS["fcc-b-radiated-3m"]["points"])
    with pytest.raises(RFAnalysisError, match="No spectrum"):
        load_spectrum_csv(write(tmp_path, "a,b\n1,2\n"))
