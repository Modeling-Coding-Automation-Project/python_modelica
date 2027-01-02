"""Check the PWM gate drives, freewheel paths and balanced Y load."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from tests import ROOT


def test_three_phase_inverter(tmp_path):
    diagram = json.loads(
        (ROOT / "documents/guides/three-phase-inverter.json").read_bytes())
    settings = diagram["settings"]
    assert settings["time_step"] == 10e-6
    assert settings["end_time"] == 0.1
    assert settings["controller_time_step"] == 100e-6
    store = ProjectStore(tmp_path)
    project = store.create("", "inverter", diagram)
    store.run(project["path"], project["revision"])
    with np.load(tmp_path / "inverter/result.npz", allow_pickle=False) as result:
        time = result["time"]
        assert_allclose(time, np.arange(10001) * 10e-6, atol=1e-14)
        # Each command is sampled at the centre of a carrier period and held
        # from one triangle minimum to the next.
        frequency, carrier = 60, 10000
        period, step = np.divmod(np.arange(len(time)), 10)
        sample_time = (period + 0.5) / carrier
        triangle = 5 - np.abs(step - 5)
        poles = []
        for phase, upper in enumerate((1, 3, 5)):
            lower = upper + 1
            command = 2.5 + 2.25 * \
                np.sin(2 * np.pi * (frequency * sample_time - phase / 3))
            high = command > triangle
            for switch, sign in ((upper, 1), (lower, -1)):
                pwm = f"PWM{switch}"
                assert_allclose(result[f"{pwm}.DC_V"], command)
                assert_allclose(
                    result[f"{pwm}.Triangle_v"], triangle, atol=1e-10)
                assert_allclose(result[f"{pwm}.Cmp_vIn"],
                                sign * (command - triangle), atol=1e-10)
                assert_allclose(result[f"{pwm}.Cmp_v"],
                                15 * (high if sign == 1 else ~high))
                diode = result[f"D{switch}_i"]
                assert diode.min() >= -1e-9 and diode.max() > 10
                assert_allclose(diode * result[f"S{switch}_v"], 0, atol=1e-8)
            pole = 150 - result[f"S{upper}_v"]
            assert_allclose(pole, result[f"S{lower}_v"] - 150, atol=1e-10)
            assert_allclose(pole, np.where(high, 150, -150), atol=1.2)
            poles.append(pole)

        # The final 50 ms contain exactly three 60 Hz cycles and 500 carrier periods.
        cycle = (time >= 0.05) & (time < 0.1)
        currents = np.array([result[f"L{phase}_i"] for phase in "uvw"])
        assert_allclose(currents.sum(axis=0), 0, atol=1e-10)
        fundamental = np.exp(-2j * np.pi * frequency * time[cycle])
        phases = np.mean(currents[:, cycle] * fundamental, axis=1)
        assert_allclose(
            phases / phases[0], np.exp(-2j * np.pi * np.arange(3) / 3), atol=5e-4)
        assert_allclose(
            np.sqrt(np.mean(currents[:, cycle] ** 2, axis=1)), 7.76, atol=0.01)
        line = poles[0] - poles[1]
        assert_allclose(
            np.sqrt(2) * abs(np.mean(line[cycle] * fundamental)), 160.05, atol=0.05)
