"""Check the six switching sectors, freewheel paths and balanced Y load."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from tests import ROOT


def test_three_phase_inverter(tmp_path):
    diagram = json.loads((ROOT / "work/my_model/diagram.json").read_bytes())
    store = ProjectStore(tmp_path)
    project = store.create("", "inverter", diagram)
    store.run(project["path"], project["revision"])
    with np.load(tmp_path / "inverter/result.npz", allow_pickle=False) as result:
        time = result["time"]
        # Check the third 60 Hz cycle after the initial transient.
        frequency = 60
        cycle = (time >= 2 / frequency) & (time < 3 / frequency)
        currents = np.array([result[f"L{phase}_i"] for phase in "uvw"])
        assert_allclose(currents.sum(axis=0), 0, atol=1e-10)
        poles = []
        for phase, upper in enumerate((1, 3, 5)):
            lower = upper + 1
            high = (np.floor(time * 6 * frequency + 1e-9) - 2 * phase) % 6 < 3
            assert_allclose(result[f"G{upper}_v"], 15 * high)
            assert_allclose(result[f"G{lower}_v"], 15 * ~high)
            rising = np.flatnonzero(np.diff(result[f"G{upper}_v"]) > 0) + 1
            assert_allclose(np.diff(time[rising]), 1 / frequency)
            pole = 150 - result[f"S{upper}_v"]
            assert_allclose(pole, result[f"S{lower}_v"] - 150, atol=1e-10)
            assert_allclose(pole, np.where(high, 150, -150), atol=1.2)
            poles.append(pole)
            for switch in (upper, lower):
                diode = result[f"D{switch}_i"]
                assert diode.min() >= -1e-9 and diode.max() > 10
                assert_allclose(diode * result[f"S{switch}_v"], 0, atol=1e-8)
        line = poles[0] - poles[1]
        assert_allclose(np.sqrt(np.mean(line[cycle] ** 2)), 243.61, atol=0.05)
        assert_allclose(np.sqrt(np.mean(currents[:, cycle] ** 2, axis=1)), 10.75, atol=0.01)
