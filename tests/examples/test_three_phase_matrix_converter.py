"""Test direct AC conversion, bidirectional conduction and heat in all nine cells."""

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.libraries import load_diagram
from tests import ROOT


def test_three_phase_matrix_converter(tmp_path):
    example = ROOT / "src/python_modelica/examples/three_phase_matrix_converter"
    store = ProjectStore(tmp_path)
    diagram = load_diagram(example)
    assert diagram["settings"]["controller_time_step"] == 100e-6
    project = store.create("", "matrix", diagram)
    store.run(project["path"], project["revision"])
    with np.load(tmp_path / "matrix/result.npz", allow_pickle=False) as result:
        dt = 2e-6
        time = result["time"]
        assert_allclose(time, np.arange(40001) * dt)
        # The first R→U pulse starts and ends inside the first 100 µs control tick.
        edges = np.flatnonzero(np.diff(result["Sru.Gate_V"])) + 1
        assert_allclose(time[edges[:2]], [14e-6, 18e-6])
        for out in "uvw":
            # Exactly one input per output, including the zero vectors.
            cells = [f"S{phase}{out}" for phase in "rst"]
            gates = np.array([result[f"{cell}.Gate_V"] for cell in cells])
            assert np.isin(gates, [0, 12]).all()
            assert_allclose(gates.sum(axis=0), 12)
            for cell in cells:
                current = result[f"{cell}.Q1_i"]
                assert current.min() < -10 and current.max() > 10
                assert_allclose(current, -result[f"{cell}.Q2_i"], atol=1e-8)
                power = current * (result[f"{cell}.Q1_v"] - result[f"{cell}.Q2_v"])
                assert_allclose(result[f"{cell}.Chip_Q_flow"], power, atol=1e-7)
                temperature = result[f"{cell}.Chip_T"]
                # Compare with a left-endpoint approximation to the RK4 heat integral.
                rise = power[:-1].sum() * dt / (0.002 * 400)
                assert rise > 0.1
                assert_allclose(temperature[-1] - temperature[0], rise, atol=1e-4)

        # Use one complete output cycle, excluding the duplicate endpoint.
        window = slice(20000, 40000)

        def fundamental(waves, frequency):
            phase = np.exp(-2j * np.pi * frequency * time[window])
            return np.sqrt(2) * np.mean(waves[:, window] * phase, axis=1)

        def line_voltages(phases):
            return phases - np.roll(phases, -1, axis=0)

        source = np.array([result[f"V{k}_v"] for k in "rst"])
        load = np.array([result[f"L{k}_v"] + result[f"R{k}_v"] for k in "uvw"])
        assert_allclose(abs(fundamental(line_voltages(source), 50)), 200)
        assert_allclose(abs(fundamental(line_voltages(load), 25)), 120, atol=1)
        currents = np.array([result[f"L{k}_i"] for k in "uvw"])
        assert_allclose(currents.sum(axis=0), 0, atol=1e-8)
        phasors = fundamental(currents, 25)
        assert_allclose(abs(phasors), 8.4, atol=0.1)
        assert_allclose(phasors / phasors[0], np.exp(-2j * np.pi * np.arange(3) / 3), atol=0.01)
