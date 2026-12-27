"""The validation of SolidCraft's flow solver (examples/solidcraft/cfd-validation) still reads its tables and still agrees with them."""
import importlib.util

import numpy as np
import pytest

from embeddyn.mechatronics.devboards import EXAMPLES

HERE = EXAMPLES.parent / "solidcraft" / "cfd-validation"
spec = importlib.util.spec_from_file_location("cfd_validate", HERE / "validate.py")
validate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validate)
SOLVER = validate.SOLIDCRAFT / "companion/cfd-solvers-rs/target/release/cfd-solve"


def test_the_tables_are_whole():
    for name, ends in (("ghia1982_u.csv", (1.0, 0.0)), ("ghia1982_v.csv", (0.0, 0.0))):
        at, known = validate.table(name)
        assert len(at) == 17 and set(known) == {100, 400, 1000} and np.all(np.diff(at) < 0)
        assert all((v[0], v[-1]) == ends for v in known.values())
    assert np.isnan(validate.table("ghia1982_v.csv")[1][400]).sum() == 1         # the one that its source calls probably wrong


@pytest.mark.skipif(not SOLVER.is_file(), reason="SolidCraft's solver is not built")
def test_a_coarse_cavity_agrees_with_ghia(tmp_path):
    got = validate.ran(SOLVER, "second", 100, 24, tmp_path, 100)
    assert "error" not in got, got
    assert got["u"]["rms"] < 0.02 and got["v"]["rms"] < 0.02, got
