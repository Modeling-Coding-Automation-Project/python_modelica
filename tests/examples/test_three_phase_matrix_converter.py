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
    assert {b["name"]: b["parameters"]["movingAverageTime"] for b in diagram["blocks"]
            if b["type"] == "ThreePhaseSensor"} == {"InputSensor": .02, "OutputSensor": .04}
    project = store.create("", "matrix", diagram)
    store.run(project["path"], project["revision"])
    with np.load(tmp_path / "matrix/result.npz", allow_pickle=False) as result:
        dt = 2e-6
        time = result["time"]
        assert_allclose(time, np.arange(40001) * dt)
        # The first R→U pulse starts and ends inside the first 100 µs control tick.
        edges = np.flatnonzero(np.diff(result["Sru.Gate_V"])) + 1
        assert_allclose(time[edges[:2]], [14e-6, 18e-6])
        switch_losses = np.zeros_like(time)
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
                power = current * \
                    (result[f"{cell}.Q1_v"] - result[f"{cell}.Q2_v"])
                assert_allclose(
                    result[f"{cell}.Chip_Q_flow"], power, atol=1e-7)
                switch_losses += result[f"{cell}.Chip_Q_flow"]
                temperature = result[f"{cell}.Chip_T"]
                # Compare with a left-endpoint approximation to the RK4 heat integral.
                rise = power[:-1].sum() * dt / (0.002 * 400)
                assert rise > 0.1
                assert_allclose(temperature[-1] -
                                temperature[0], rise, atol=1e-4)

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
        # The probes enclose just the nine switches. The load reference is
        # its floating star point, so each measured voltage spans a full RL leg.
        for k, (phase, row) in enumerate(zip("abc", "rst")):
            row_current = sum(result[f"S{row}{out}.Q1_i"] for out in "uvw")
            assert_allclose(result["InputSensor_v" + phase],
                            result[f"Cf{row}_v"], atol=1e-8)
            assert_allclose(
                result["InputSensor_i" + phase], row_current, atol=1e-8)
            assert_allclose(
                result["OutputSensor_v" + phase], load[k], atol=1e-8)
            assert_allclose(
                result["OutputSensor_i" + phase], currents[k], atol=1e-8)
        # Compare each filtered reading with its own one-cycle trailing mean.
        # The instantaneous balance still holds before the two different filters.
        raw = {}
        for sensor, width in (("InputSensor", 10000), ("OutputSensor", 20000)):
            va, vb, vc = (result[sensor + "_v" + phase] for phase in "abc")
            ia, ib, ic = (result[sensor + "_i" + phase] for phase in "abc")
            p = raw[sensor] = va * ia + vb * ib + vc * ic
            q = ((vb - vc) * ia + (vc - va) * ib + (va - vb) * ic) / np.sqrt(3)
            end = np.arange(1, len(time) + 1)
            start = np.maximum(0, end - width)
            for key, values in (("activePower", p), ("reactivePower", q), ("apparentPower", np.hypot(p, q))):
                integral = np.r_[0, values.cumsum()]
                expected = (integral[end] - integral[start]) / (end - start)
                assert_allclose(
                    result[sensor + "_" + key], expected, atol=1e-7)
            assert result[sensor + "_activePower"][window].mean() > 0
        assert_allclose(raw["OutputSensor"],
                        (load * currents).sum(axis=0), atol=1e-7)
        assert_allclose(raw["InputSensor"] -
                        raw["OutputSensor"], switch_losses, atol=1e-7)

        phasors = fundamental(currents, 25)
        assert_allclose(abs(phasors), 8.4, atol=0.1)
        assert_allclose(
            phasors / phasors[0], np.exp(-2j * np.pi * np.arange(3) / 3), atol=0.01)
