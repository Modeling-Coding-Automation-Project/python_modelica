"""Check the PWM gate drives, freewheel paths and balanced Y load."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from tests import ROOT


def test_three_phase_inverter(tmp_path):
    diagram = json.loads((ROOT / "documents/guides/three-phase-inverter.json").read_bytes())
    store = ProjectStore(tmp_path)
    project = store.create("", "inverter", diagram)
    store.run(project["path"], project["revision"])
    with np.load(tmp_path / "inverter/result.npz", allow_pickle=False) as result:
        time = result["time"]
        # Each command is sampled at the centre of a carrier period and held
        # from one triangle minimum to the next.
        frequency, carrier = 60, 2160
        periods = time * carrier
        sample_time = (np.floor(periods + 1e-9) + 0.5) / carrier
        triangle = 10 * np.abs(periods - np.round(periods))
        poles = []
        for phase, upper in enumerate((1, 3, 5)):
            lower = upper + 1
            command = 2.5 + 2.25 * np.sin(2 * np.pi * (frequency * sample_time - phase / 3))
            high = command > triangle
            for switch, sign in ((upper, 1), (lower, -1)):
                pwm = f"PWM{switch}"
                assert_allclose(result[f"{pwm}.DC_V"], command)
                assert_allclose(result[f"{pwm}.Triangle_v"], triangle, atol=1e-10)
                assert_allclose(result[f"{pwm}.Cmp_vIn"], sign * (command - triangle), atol=1e-10)
                assert_allclose(result[f"{pwm}.Cmp_v"], 15 * (high if sign == 1 else ~high))
                diode = result[f"D{switch}_i"]
                assert diode.min() >= -1e-9 and diode.max() > 10
                assert_allclose(diode * result[f"S{switch}_v"], 0, atol=1e-8)
            pole = 150 - result[f"S{upper}_v"]
            assert_allclose(pole, result[f"S{lower}_v"] - 150, atol=1e-10)
            assert_allclose(pole, np.where(high, 150, -150), atol=1.2)
            poles.append(pole)

        # Measure the 60 Hz component after two cycles of settling.
        cycle = (time >= 2 / frequency) & (time < 3 / frequency)
        currents = np.array([result[f"L{phase}_i"] for phase in "uvw"])
        assert_allclose(currents.sum(axis=0), 0, atol=1e-10)
        fundamental = np.exp(-2j * np.pi * frequency * time[cycle])
        phases = np.mean(currents[:, cycle] * fundamental, axis=1)
        assert_allclose(phases / phases[0], np.exp(-2j * np.pi * np.arange(3) / 3), atol=1e-6)
        assert_allclose(np.sqrt(np.mean(currents[:, cycle] ** 2, axis=1)), 7.51, atol=0.01)
        line = poles[0] - poles[1]
        assert_allclose(np.sqrt(2) * abs(np.mean(line[cycle] * fundamental)), 163.93, atol=0.05)
