"""Verify scalar rate boundaries in generated and in-memory physical models."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations import runner
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit, series
from tests.support.models import load_model, solve


def simulate(tmp_path, data, **steps):
    data["settings"].update(
        time_step=.001, end_time=.010, domain_time_steps=steps)
    model = load_model(tmp_path, data)
    simulator = runner._load_simulator(tmp_path / "project")
    actual = runner.record(simulator)
    direct = solve(model, SimulationSettings(**data["settings"]))
    assert_allclose(actual.time, direct.time)
    for key, values in actual.variables.items():
        assert_allclose(values, direct.variables[key], atol=1e-11, err_msg=key)
    return simulator, actual.variables


@pytest.mark.parametrize("solver, capacitor", [("rk4", False), ("rk45", False), ("rk4", True)])
def test_source_and_branch_observations_follow_the_domain_clock(tmp_path, solver, capacitor):
    data = series("R1", "C1", source="Vac1") if capacitor else series(
        "R1", source="Vac1")
    data["settings"].update(solver=solver, output_interval=.0005)
    simulator, y = simulate(tmp_path, data, electrical=.003)
    # A half-millisecond logging tick must never trigger a fresh AC reading.
    ticks = np.arange(0, 21, 1 if solver == "rk45" else 2) // 6 * .003
    ticks[-1] = .010
    source = np.sin(2 * np.pi * ticks)
    assert_allclose(y["Vac1_v"], source)
    assert_allclose(y["R1_v"] + y.get("C1_v", 0), source, atol=1e-12)
    assert_allclose(y["R1_i"], (source - y.get("C1_v", 0)) / 100)
    assert bool(simulator.state_names) == capacitor


@pytest.mark.parametrize("delay, tau", [(0, 0), (1, 0), (0, .01)])
def test_heat_bridge_and_electrical_pwm(tmp_path, delay, tau):
    data = circuit("Pulse1", "C1", "Rheat1", "Mass1", "GND1", wires=[
        ("Pulse1.p", "Rheat1.p"), ("Rheat1.n", "C1.p"), ("C1.n", "Pulse1.n"),
        ("Pulse1.n", "GND1.p"), ("Rheat1.heatPort", "Mass1.p"),
    ])
    data["blocks"][2]["parameters"].update(R=100, delaySteps=delay, tau=tau)
    simulator, y = simulate(tmp_path, data, electrical=.002, thermal=.003)
    if not (delay or tau):
        assert not simulator.rate_strides
        assert y["C1_v"][1] > 0 and y["Mass1_T"][1] > y["Mass1_T"][0]
        return
    assert simulator.rate_strides == (2, 3)
    assert simulator.pulse_groups == (True, False)
    assert_allclose(y["C1_v"][:2], 0)
    # The 1 J/K mass receives every held power sample, even when its
    # three-tick period ends with only one tick left in the simulation.
    energy = np.cumsum(.001 * y["Rheat1_Q_flow"][:-1])
    ends = np.array([3, 6, 9, 10])
    assert_allclose(y["Mass1_T"][ends] - y["Mass1_T"]
                    [0], energy[ends - 1], atol=1e-12)
    assert_allclose(np.diff(y["Mass1_T"])[[0, 1, 3, 4, 6, 7]], 0)


@pytest.mark.parametrize("delay, tau", [(0, 0), (1, 0), (0, .002)])
def test_dc_motor_only_splits_with_a_sampled_drive(tmp_path, delay, tau):
    data = circuit("V1", "Motor1", "RRef1", "GND1", wires=[
        ("V1.p", "Motor1.p"), ("V1.n", "Motor1.n"), ("V1.n",
                                                     "GND1.p"), ("Motor1.support", "RRef1.p"),
    ])
    data["blocks"][1]["parameters"].update(
        R=0, L=1, delaySteps=delay, timeConstant=tau)
    simulator, y = simulate(tmp_path, data, electrical=.002, rotational=.004)
    if not (delay or tau):
        assert not simulator.rate_strides
        assert y["Motor1_i"][1] > 0 and y["Motor1_w"][1] > 0
        return
    assert_allclose(y["Motor1_i"][:4], [0, 0, .024, .024])
    assert_allclose(y["Motor1_w"][:4], 0)
    # Unit torque constant and inertia. Integrate the delayed or filtered
    # torque from the first winding update through the first shaft update.
    duration = .001 if delay else .002 + tau * np.expm1(-.002 / tau)
    assert_allclose(y["Motor1_w"][4], .024 * duration)


@pytest.mark.parametrize("split", [False, True])
def test_three_phase_neutral_and_active_phase_bridge(tmp_path, split):
    if split:
        data = circuit("YLoad1", "PhaseSplitter1", "V1", "GND1", wires=[
            ("PhaseSplitter1.abc", "YLoad1.abc"), ("V1.p", "PhaseSplitter1.a"),
            ("V1.n", "GND1.p"), ("PhaseSplitter1.b",
                                 "GND1.p"), ("PhaseSplitter1.c", "GND1.p"),
            ("YLoad1.n", "GND1.p"),
        ])
    else:
        data = circuit("YLoad1", "Vac3ph1", "GND1", wires=[
            ("Vac3ph1.abc", "YLoad1.abc"), ("Vac3ph1.n",
                                            "GND1.p"), ("YLoad1.n", "GND1.p"),
        ])
    data["blocks"][0]["parameters"].update(R=1, L=.01)
    simulator, y = simulate(tmp_path, data, threePhase=.003, electrical=.002)
    if split:
        assert not simulator.rate_strides
        assert y["YLoad1_ia"][1] > 0
    else:
        assert simulator.rate_strides == (3,)
        assert_allclose(y["YLoad1_ia"][:3], 0)
        assert y["YLoad1_ia"][3] > 0


@pytest.mark.parametrize("delay", [0, 1])
def test_interface_does_not_limit_an_unrelated_electrical_network(tmp_path, delay):
    data = circuit("Pulse1", "C1", "R1", "GND1", "TInterface1", "F1", "Body1", "Ref1", wires=[
        ("Pulse1.p", "R1.p"), ("R1.n", "C1.p"), ("C1.n",
                                                 "Pulse1.n"), ("Pulse1.n", "GND1.p"),
        ("F1.p", "TInterface1.p"), ("F1.n", "TInterface1.n"), ("Ref1.p", "F1.n"),
        ("TInterface1.frame_b", "Body1.frame_a"),
    ])
    data["blocks"][4]["parameters"]["delaySteps"] = delay
    simulator, y = simulate(tmp_path, data, electrical=.002,
                            translational=.007, multibody=.005)
    assert_allclose(y["C1_v"][:2], 0)
    assert y["C1_v"][2] > 0
    assert simulator.motion_stride == (5 if delay else 1)
    # A 1 N load accelerates a 1 kg rigid body. Its velocity is returned
    # directly to the interface so the shaft is never integrated twice.
    expected = [0] * 5 + [.004] * 5 + [.009] if delay else np.arange(11) * .001
    assert_allclose(y["Body1_vx"], expected)
    assert_allclose(y["TInterface1_v"], expected)
