"""PMSM winding, shaft and three-phase network equations."""

import json

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica import ProjectStore
from src.python_modelica.app import create_viewer_app
from src.python_modelica.simulations import runner
from src.python_modelica.simulations.settings import SimulationSettings
from tests import ROOT
from tests.support.circuits import circuit
from tests.support.models import load_model, solve


@pytest.mark.parametrize("connection", ["floating", "grounded", "open_ends", "delta"])
def test_locked_salient_rotor_winding_currents_and_torque(tmp_path, connection):
    # A locked rotor at zero angle gives three independent RL step responses.
    blocks = ["PMSM1", "V1", "V2", "V3", "GND1", "RRef1", "PhaseSplitter1"]
    wires = [("PhaseSplitter1.abc", "PMSM1.abc"), ("PMSM1.R", "RRef1.p")]
    for n, phase in enumerate("abc", 1):
        wires.extend(
            [(f"V{n}.p", f"PhaseSplitter1.{phase}"), (f"V{n}.n", "GND1.p")])
    voltage = np.array([1., 4., -1.])
    if connection == "grounded":
        wires.append(("PMSM1.n", "GND1.p"))
    elif connection == "open_ends":
        blocks.append("GroundedNeutral1")
        wires.append(("PMSM1.abc2", "GroundedNeutral1.abc"))
    elif connection == "delta":
        blocks.append("PhasePermute1")
        wires.extend([("PMSM1.abc", "PhasePermute1.abc"),
                     ("PhasePermute1.out", "PMSM1.abc2")])
    data = circuit(*blocks, wires=wires)
    data["blocks"][0]["parameters"]["Lq"] = 0.00044
    for source, v in zip(data["blocks"][1:4], voltage, strict=True):
        source["parameters"]["V"] = float(v)
    model = load_model(tmp_path, data)
    result = solve(model, SimulationSettings(time_step=1e-5, end_time=0.001))
    values = result.variables
    if connection == "floating":
        voltage -= voltage.mean()
    elif connection == "delta":
        voltage -= np.roll(voltage, -1)
    a, b, c = voltage
    vd, vq, v0 = (2 * a - b - c) / 3, (b - c) / np.sqrt(3), voltage.mean()
    for key, v in zip("abc", voltage, strict=True):
        assert_allclose(values["PMSM1_v" + key], v)
    for axis, v, inductance in zip("dq0", (vd, vq, v0), (0.00022, 0.00044, 0.00016), strict=True):
        current = v / 0.013 * (1 - np.exp(-0.013 * result.time / inductance))
        assert_allclose(values["PMSM1_i" + axis], current, atol=1e-11)
    d, q = values["PMSM1_id"], values["PMSM1_iq"]
    torque = 1.5 * 6 * q * (0.03 + (0.00022 - 0.00044) * d)
    assert_allclose(values["PMSM1_Te"], torque)
    assert_allclose(values["PMSM1_tau"], -torque)
    currents = np.array([values["PMSM1_i" + key] for key in "abc"])
    if connection == "delta":
        currents -= np.roll(currents, 1, axis=0)
    for n, current in enumerate(currents, 1):
        assert_allclose(values[f"V{n}_i"], -current, atol=1e-12)


def test_open_stator_back_emf_and_viscous_drag(tmp_path):
    data = circuit("PMSM1")
    data["blocks"][0].update(initial={"phi": 0.2, "w": 10})
    data["blocks"][0]["parameters"].update(B=0.02, theta0=-np.pi / 2)
    model = load_model(tmp_path, data)
    result = solve(model, SimulationSettings(time_step=0.0001, end_time=0.01))
    speed = 10 * np.exp(-2 * result.time)
    angle = 6 * (0.2 + (10 - speed) / 2) - np.pi / 2
    assert_allclose(result.variables["PMSM1_w"], speed)
    for n, phase in enumerate("abc"):
        assert_allclose(result.variables["PMSM1_i" + phase], 0)
        emf = -6 * speed * 0.03 * np.sin(angle - 2 * np.pi * n / 3)
        assert_allclose(result.variables["PMSM1_v" + phase], emf, atol=1e-12)
    assert_allclose(result.variables["PMSM1_Te"], 0)


def test_damped_case_reacts_to_rotor_torque(tmp_path):
    data = circuit("PMSM1", "GroundedNeutral1", "RDamp1", "RRef1", wires=[
        ("PMSM1.abc", "GroundedNeutral1.abc"),
        ("PMSM1.C", "RDamp1.p"), ("RDamp1.n", "RRef1.p"),
    ])
    data["blocks"][0]["initial"] = {"iq": 1}
    data["blocks"][2]["parameters"]["d"] = 2
    result = solve(load_model(tmp_path, data),
                   SimulationSettings(time_step=1e-5, end_time=0.001))
    y = result.variables
    assert_allclose(y["PMSM1_Te"][0], 0.27)
    assert_allclose(2 * y["RDamp1_w"], -y["PMSM1_Te"])
    shaft_speed = y["PMSM1_w"] + y["RDamp1_w"]
    impulse = np.trapezoid(y["PMSM1_Te"], result.time)
    assert_allclose(
        0.01 * (shaft_speed[-1] - shaft_speed[0]), impulse, atol=1e-10)


def test_three_phase_supply_and_mechanical_load(tmp_path):
    data = json.loads((ROOT / "documents/guides/pmsm.json").read_bytes())
    ProjectStore(tmp_path).create("", "pmsm", data)
    result = runner.run(tmp_path / "pmsm")
    y = result.variables
    assert_allclose(y["PMSM1_ia"] + y["PMSM1_ib"] +
                    y["PMSM1_ic"], 0, atol=1e-11)
    assert_allclose(y["PMSM1_tau"], -0.01 * y["PMSM1_w"])
    assert_allclose(y["PMSM1_Te"], 0.27 * y["PMSM1_iq"])
    assert np.ptp(y["PMSM1_w"]) > 1
    # Total motor input equals the change in stored magnetic and kinetic
    # energy plus copper losses. The shaft torque is positive into the motor.
    power = y["PMSM1_tau"] * y["PMSM1_w"]
    for phase in "abc":
        current = y["PMSM1_i" + phase]
        power += current * (y["PMSM1_v" + phase] - 0.013 * current)
    energy = 0.5 * 0.01 * y["PMSM1_w"]**2 + 0.75 * \
        0.00022 * (y["PMSM1_id"]**2 + y["PMSM1_iq"]**2)
    assert_allclose(np.trapezoid(power, result.time),
                    energy[-1] - energy[0], atol=2e-6)

    viewer = create_viewer_app(tmp_path, build=False).test_client()
    info = viewer.get("/api/results/data?path=pmsm").json
    signals = {s["quantity"]: s["unit"]
               for s in info["signals"] if s["block"] == "PMSM1"}
    assert signals == {
        **dict.fromkeys(("ia", "ib", "ic", "id", "iq", "i0"), "A"),
        **dict.fromkeys(("va", "vb", "vc", "vd", "vq", "v0"), "V"),
        "phi": "rad", "w": "rad/s", "tau": "N·m", "Te": "N·m",
    }
