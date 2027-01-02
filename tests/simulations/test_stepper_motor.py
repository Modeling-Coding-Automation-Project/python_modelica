"""Two-phase stepper winding polarities, rotor position and power balance."""

from math import pi

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.app import create_viewer_app
from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import load_model, solve


def test_locked_rotor_has_two_independent_rl_windings(tmp_path):
    # The positive supply terminal feeds A+ on one winding and B− on the other.
    data = circuit("Stepper1", "V1", "V2", "GND1", "RRef1", wires=[
        ("V1.p", "Stepper1.ap"), ("Stepper1.an", "V1.n"), ("V1.n", "GND1.p"),
        ("V2.p", "Stepper1.bn"), ("Stepper1.bp", "V2.n"), ("V2.n", "GND1.p"),
        ("Stepper1.R", "RRef1.p"),
    ])
    motor, a, b = data["blocks"][:3]
    motor["parameters"].update(Rs=4, L=0.008, k=0.1)
    a["parameters"]["V"] = 4
    b["parameters"]["V"] = 2
    model = load_model(tmp_path, data)
    result = solve(model, SimulationSettings(time_step=1e-5, end_time=0.01))
    y = result.variables
    response = 1 - np.exp(-result.time / 0.002)
    assert_allclose(y["Stepper1_va"], 4)
    assert_allclose(y["Stepper1_vb"], -2)
    assert_allclose(y["Stepper1_ia"], response)
    assert_allclose(y["Stepper1_ib"], -0.5 * response)
    assert_allclose(y["V1_i"], -y["Stepper1_ia"])
    assert_allclose(y["V2_i"], y["Stepper1_ib"])
    assert_allclose(y["Stepper1_w"], 0)
    assert_allclose(y["Stepper1_Te"], -0.05 * response)
    assert_allclose(y["Stepper1_tau"], -y["Stepper1_Te"])


def test_coasting_rotor_generates_quadrature_back_emf_in_open_windings(tmp_path):
    data = circuit("Stepper1")
    motor = data["blocks"][0]
    motor["initial"] = {"phi": pi / 400, "w": 10}
    motor["parameters"].update(J=0.0002, B=0.01)
    result = solve(load_model(tmp_path, data),
                   SimulationSettings(time_step=5e-5, end_time=0.04))
    y = result.variables
    w = 10 * np.exp(-50 * result.time)
    phi = pi / 400 + (10 - w) / 50
    # The default 1.8° full step gives 50 electrical cycles per revolution.
    assert_allclose(y["Stepper1_w"], w)
    assert_allclose(y["Stepper1_phi"], phi)
    assert_allclose(y["Stepper1_va"], -0.05 * w * np.sin(50 * phi), atol=1e-11)
    assert_allclose(y["Stepper1_vb"], 0.05 * w * np.cos(50 * phi), atol=1e-11)
    for key in ("ia", "ib", "Te", "tau"):
        assert_allclose(y[f"Stepper1_{key}"], 0)


def test_driven_shaft_has_one_shorted_and_one_open_winding(tmp_path):
    data = circuit("Stepper1", "GND1", "Omega1", "RRef1", wires=[
        ("Stepper1.ap", "GND1.p"), ("Stepper1.an",
                                    "GND1.p"), ("Stepper1.bn", "GND1.p"),
        ("Stepper1.R", "Omega1.p"), ("Omega1.n", "RRef1.p"),
    ])
    data["blocks"][2]["parameters"]["w0"] = 20
    result = solve(load_model(tmp_path, data),
                   SimulationSettings(time_step=1e-5, end_time=0.01))
    y = result.variables
    # At 20 rad/s both the electrical angular frequency and Rs/L equal 1000.
    # The shorted winding obeys 0.005 dia/dt + 5 ia = sin(1000 t).
    theta = 1000 * result.time
    ia = 0.1 * (np.sin(theta) - np.cos(theta) + np.exp(-theta))
    assert_allclose(y["Stepper1_ia"], ia, atol=1e-9)
    assert_allclose(y["Stepper1_va"], 0)
    assert_allclose(y["Stepper1_ib"], 0)
    assert_allclose(y["Stepper1_vb"], np.cos(theta), atol=1e-11)
    assert_allclose(y["Stepper1_tau"], 0.001 * 20 + 0.05 * ia * np.sin(theta))


@pytest.mark.parametrize("direction, step", [(1, pi / 100), (-1, pi / 200)])
def test_b_phase_moves_loaded_rotor_one_step_and_conserves_energy(tmp_path, direction, step):
    # Start aligned with A, then short A and energize B. The sign of the
    # excitation determines which adjacent stable position the shaft reaches.
    data = circuit("Stepper1", "V1", "GND1", "RDamp1", "RRef1", wires=[
        ("Stepper1.ap", "GND1.p"), ("Stepper1.an", "GND1.p"),
        ("V1.p", "Stepper1.bp"), ("Stepper1.bn", "V1.n"), ("V1.n", "GND1.p"),
        ("Stepper1.R", "RDamp1.p"), ("RDamp1.n",
                                     "RRef1.p"), ("Stepper1.C", "RRef1.p"),
    ])
    data["blocks"][0]["parameters"]["stepAngle"] = step
    data["blocks"][1]["parameters"]["V"] = 5 * direction
    data["blocks"][3]["parameters"]["d"] = 0.0015
    data["settings"].update(time_step=5e-5, end_time=0.1)
    model = load_model(tmp_path, data)
    direct = solve(model, SimulationSettings(**data["settings"]))
    result = run(tmp_path / "project")
    y = result.variables
    assert_allclose(result.time, direct.time)
    for key, values in direct.variables.items():
        assert_allclose(y[key], values, atol=1e-10, err_msg=key)

    ia, ib = y["Stepper1_ia"], y["Stepper1_ib"]
    phi, w = y["Stepper1_phi"], y["Stepper1_w"]
    assert_allclose(phi[-1], direction * step, atol=1e-7)
    assert_allclose(w[-1], 0, atol=1e-5)
    assert_allclose(y["Stepper1_tau"], -0.0015 * w)
    assert_allclose(y["RDamp1_w"], w)
    theta = pi * phi / (2 * step)
    assert_allclose(y["Stepper1_Te"], 0.05 *
                    (ib * np.cos(theta) - ia * np.sin(theta)), atol=1e-12)
    # Source power supplies magnetic and kinetic energy, copper losses,
    # internal viscous drag and the external shaft damper.
    power = -y["V1_v"] * y["V1_i"] - 5 * \
        (ia**2 + ib**2) - (0.001 + 0.0015) * w**2
    energy = 0.5 * (0.005 * (ia**2 + ib**2) + 1e-5 * w**2)
    assert_allclose(np.trapezoid(power, result.time),
                    energy[-1] - energy[0], atol=2e-6)

    viewer = create_viewer_app(tmp_path, build=False).test_client()
    info = viewer.get("/api/results/data?path=project").json
    signals = {s["quantity"]: s["unit"]
               for s in info["signals"] if s["block"] == "Stepper1"}
    assert signals == {
        "ia": "A", "ib": "A", "va": "V", "vb": "V",
        "phi": "rad", "w": "rad/s", "tau": "N·m", "Te": "N·m",
    }
