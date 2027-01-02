"""BLDC back EMF, winding connections and electromechanical energy transfer."""

from math import pi

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import load_model, solve


def simulate(tmp_path, data):
    model = load_model(tmp_path, data)
    direct = solve(model, SimulationSettings(**data["settings"]))
    result = run(tmp_path / "project")
    assert_allclose(result.time, direct.time)
    for key, values in direct.variables.items():
        assert_allclose(result.variables[key], values, atol=1e-10, err_msg=key)
    return result


@pytest.mark.parametrize("pairs, direction, offset", [(1, 1, 0), (4, -1, pi / 6)])
def test_open_winding_trapezoids_over_one_mechanical_turn(tmp_path, pairs, direction, offset):
    # The phase EMFs have 120° plateaus and 60° ramps.
    # Reversing rotation also reverses the polarity.
    data = circuit("BLDC1")
    speed = direction * 2 * pi / 0.24
    motor = data["blocks"][0]
    motor["parameters"].update(N=pairs, B=0, theta0=offset, k=0.08)
    motor["initial"] = {"w": speed}
    data["settings"].update(time_step=0.001, end_time=0.24)
    result = simulate(tmp_path, data)
    y = result.variables
    assert_allclose(y["BLDC1_w"], speed)
    assert_allclose(y["BLDC1_phi"], speed * result.time)
    assert_allclose(y["BLDC1_Te"], 0)
    electrical = np.degrees(pairs * speed * result.time + offset)
    for phase, shift in zip("abc", (0, -120, 120), strict=True):
        wave = np.interp((electrical + shift) % 360,
                         [0, 30, 150, 210, 330, 360], [0, -1, -1, 1, 1, 0])
        expected = 0.08 * speed * wave
        assert_allclose(y["BLDC1_e" + phase], expected, atol=1e-11)
        assert_allclose(y["BLDC1_v" + phase], expected, atol=1e-11)
        assert_allclose(y["BLDC1_i" + phase], 0)


def drive(voltages, *blocks, wires):
    connections = [("PhaseSplitter1.abc", "BLDC1.abc"), *wires]
    for n, phase in enumerate("abc", 1):
        connections.extend(
            [(f"V{n}.p", f"PhaseSplitter1.{phase}"), (f"V{n}.n", "GND1.p")])
    data = circuit("BLDC1", "V1", "V2", "V3", "GND1",
                   "PhaseSplitter1", *blocks, wires=connections)
    for source, voltage in zip(data["blocks"][1:4], voltages, strict=True):
        source["parameters"]["V"] = voltage
    return data


@pytest.mark.parametrize("connection", ["floating", "grounded", "delta"])
def test_locked_rotor_current_and_starting_torque(tmp_path, connection):
    # At zero electrical angle, B and C produce opposite torque per ampere.
    blocks = ["RRef1"]
    wires = [("BLDC1.R", "RRef1.p")]
    if connection == "grounded":
        wires.append(("BLDC1.n", "GND1.p"))
    elif connection == "delta":
        blocks.append("PhasePermute1")
        wires.extend([("BLDC1.abc", "PhasePermute1.abc"),
                     ("PhasePermute1.out", "BLDC1.abc2")])
    data = drive([1, 2, 0], *blocks, wires=wires)
    result = solve(load_model(tmp_path, data),
                   SimulationSettings(time_step=1e-5, end_time=0.01))
    y = result.variables
    voltage = np.array([1., 2., 0.])
    if connection == "floating":
        voltage -= voltage.mean()
    elif connection == "delta":
        voltage -= np.roll(voltage, -1)
    # Each winding is a 0.5 Ω, 1 mH RL circuit when the rotor is locked.
    currents = voltage[:, None] / 0.5 * (1 - np.exp(-result.time / 0.002))
    lines = currents - \
        np.roll(currents, 1, axis=0) if connection == "delta" else currents
    for j, phase in enumerate("abc"):
        assert_allclose(y["BLDC1_v" + phase], voltage[j], atol=1e-12)
        assert_allclose(y["BLDC1_i" + phase], currents[j], atol=1e-12)
        assert_allclose(y[f"V{j + 1}_i"], -lines[j], atol=1e-12)
        assert_allclose(y["BLDC1_e" + phase], 0)
    assert_allclose(y["BLDC1_Te"], 0.05 * (currents[1] - currents[2]))
    assert_allclose(y["BLDC1_tau"], -y["BLDC1_Te"])


@pytest.mark.parametrize("grounded", [False, True])
def test_loaded_shaft_neutral_and_energy_balance(tmp_path, grounded):
    wires = [("BLDC1.R", "RDamp1.p"), ("RDamp1.n",
                                       "RRef1.p"), ("BLDC1.C", "RRef1.p")]
    if grounded:
        wires.append(("BLDC1.n", "GND1.p"))
    data = drive([0, 2, -2], "RDamp1", "RRef1", wires=wires)
    data["blocks"][6]["parameters"]["d"] = 0.002
    data["settings"].update(time_step=2e-5, end_time=0.06)
    result = simulate(tmp_path, data)
    y = result.variables

    currents = np.array([y["BLDC1_i" + p] for p in "abc"])
    emfs = np.array([y["BLDC1_e" + p] for p in "abc"])
    w = y["BLDC1_w"]
    assert w.max() > 20
    assert_allclose(y["BLDC1_tau"], -0.002 * w)
    assert_allclose(y["BLDC1_Te"] * w, np.sum(emfs *
                    currents, axis=0), atol=1e-11)
    # The trapezoids contain a zero-sequence component. An isolated
    # neutral shifts in voltage, while a grounded one conducts current.
    assert_allclose(y["BLDC1_i0"], currents.mean(axis=0), atol=1e-12)
    if grounded:
        assert_allclose(y["BLDC1_v0"], 0, atol=1e-12)
        assert np.max(np.abs(y["BLDC1_i0"])) > 0.5
    else:
        assert_allclose(y["BLDC1_i0"], 0)
        assert_allclose(y["BLDC1_v0"], emfs.mean(axis=0), atol=1e-12)
    # Input energy minus copper, rotor and load losses equals the change
    # in the three winding energies and rotor kinetic energy.
    i2 = np.sum(currents**2, axis=0)
    source = -sum(y[f"V{n}_v"] * y[f"V{n}_i"] for n in range(1, 4))
    power = source - 0.5 * i2 - (0.0002 + 0.002) * w**2
    energy = 0.5 * (0.001 * i2 + 0.0002 * w**2)
    assert_allclose(np.trapezoid(power, result.time),
                    energy[-1] - energy[0], atol=5e-7)
