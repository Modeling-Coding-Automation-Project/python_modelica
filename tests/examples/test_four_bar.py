"""Closed-loop simulation through the project and generated-code APIs."""

import json

import numpy as np
from numpy.testing import assert_allclose
import pytest
from scipy.integrate import solve_ivp

from src.python_modelica.app import create_mechanism_app
from src.python_modelica.simulations import runner
from src.python_modelica.simulations.settings import SimulationSettings
from tests import ROOT
from tests.support.circuits import circuit
from tests.support.models import load_model, solve


def four_bar():
    return json.loads((ROOT / "src/python_modelica/examples/four_bar.json").read_bytes())


def test_drive_four_bar_from_a_rotational_interface(tmp_path):
    diagram = four_bar()
    pivot = next(b for b in diagram["blocks"] if b["id"] == "a")
    pivot.update(type="RotationalMultibodyInterface",
                 parameters=dict(nx=0, ny=-1, nz=0), initial={})
    drive = circuit("Omega1", "RRef1", wires=[
        ("a.p", "Omega1.p"), ("a.n", "Omega1.n"), ("a.n", "RRef1.p"),
    ])
    drive["blocks"][0]["initial"] = {"phi": -np.pi / 3}
    diagram["blocks"].extend(drive["blocks"])
    diagram["connections"].extend(drive["connections"])
    diagram["settings"].update(end_time=.1)
    model = load_model(tmp_path, diagram)
    direct = solve(model, SimulationSettings(**diagram["settings"]))
    result = runner.run(tmp_path / "project")
    y = result.variables
    # The opposite arm follows the input and the coupler stays horizontal,
    # including at t=0, even though the passive joints start at zero speed.
    angle = result.time - np.pi / 3
    assert_allclose(y["Revolute1_phi"], angle, atol=1e-12)
    assert_allclose(y["Revolute4_w"], -1, atol=1e-11)
    assert_allclose(y["Body2_wy"], 0, atol=1e-11)
    # Uniform motion requires the gravitational torque of the three links.
    assert_allclose(y["Revolute1_tau"], 2 * .6 *
                    9.80665 * np.cos(angle), atol=1e-10)
    assert_allclose(y["Revolute1_tau"],
                    direct.variables["Revolute1_tau"], atol=1e-10)


def test_four_bar_projection_codegen_and_reference(tmp_path):
    diagram = four_bar()
    model = load_model(tmp_path, diagram)
    laws = model.generate_multibody()
    inertia, force = laws["Body1"]
    assert inertia.shape == (6, 6) and inertia == inertia.T
    assert {s.name for s in force.free_symbols} == {
        "wx", "wy", "wz", "gx", "gy", "gz"}
    assert laws["Revolute4"][0].shape == (5, 12)
    direct = solve(model, SimulationSettings(**diagram["settings"]))
    result = runner.run(tmp_path / "project")
    generated = (
        tmp_path / "project/sympy_physical_simulator.py").read_text(encoding="utf-8")
    assert "def _load_" in generated and "import sympy" not in generated
    y = result.variables
    assert y.keys() == direct.variables.keys()
    for key, values in direct.variables.items():
        assert_allclose(y[key], values, atol=1e-10)
    # Equivalent one-coordinate equation for the parallelogram under gravity.
    reference = solve_ivp(lambda t, state: [state[1], -6 * 9.80665 * np.cos(state[0]) / (5 * .6)],
                          (0, 2), [-np.pi / 3, 0], t_eval=result.time,
                          method="DOP853", rtol=1e-12, atol=1e-14)
    assert_allclose(y["Revolute1_phi"], reference.y[0], atol=1e-9)
    assert_allclose(y["Revolute4_w"], -reference.y[1], atol=1e-9)
    # Close the last pin at the right support, checking both position and velocity.
    angle = y["Revolute4_phi"]
    assert_allclose(y["Body3_x"] + .6 * np.cos(angle), 1, atol=2e-11, rtol=0)
    assert_allclose(y["Body3_z"] - .6 * np.sin(angle), 1, atol=2e-11, rtol=0)
    assert_allclose(y["Body3_vx"] - .6 * np.sin(angle)
                    * y["Revolute4_w"], 0, atol=1e-11)
    assert_allclose(y["Body3_vz"] - .6 * np.cos(angle)
                    * y["Revolute4_w"], 0, atol=1e-11)


def test_assemble_positions_before_preview_and_zero_time_record(tmp_path):
    diagram = four_bar()
    joint = next(b for b in diagram["blocks"] if b["name"] == "Revolute2")
    joint["initial"].update(phi=1.1, w=2)
    diagram["settings"].update(end_time=0)
    load_model(tmp_path, diagram)
    client = create_mechanism_app(tmp_path, build=False).test_client()
    preview = client.get("/api/mechanism").json["bodies"]
    y = runner.run(tmp_path / "project").variables
    for body in preview:
        pose = [y[body["name"] + "_" + key][0]
                for key in ("x", "y", "z", "qw", "qx", "qy", "qz")]
        assert_allclose(body["position"] +
                        body["quaternion"], pose, atol=1e-11)
    assert_allclose(y["Body3_x"] - y["Body2_x"], 1)
    assert_allclose(y["Body3_z"], y["Body2_z"], atol=1e-11)
    assert_allclose(y["Body2_wy"], 0, atol=1e-11)


@pytest.mark.parametrize("method", ["rk45", "radau"])
def test_four_bar_with_compliant_contact_keeps_pins_closed(tmp_path, method):
    diagram = four_bar()
    diagram["settings"].update(solver=method, end_time=.4, time_step=.002)
    floor = circuit("Fixed3", "FixedTranslation3", "ContactForce1", wires=[
        ("Fixed3.frame_b", "FixedTranslation3.frame_a"),
        ("FixedTranslation3.frame_b", "ContactForce1.frame_b"),
        ("bar.frame_a", "ContactForce1.frame_a"),
    ])
    # Body2 remains parallel to the plane, with its lower face at Body2_z.
    floor["blocks"][1]["parameters"]["offset_z"] = .43
    # The four frictionless lower corners together supply 10 kN/m and 100 N·s/m.
    floor["blocks"][2]["parameters"].update(k=2500, c=25, mu=0)
    diagram["blocks"].extend(floor["blocks"])
    diagram["connections"].extend(floor["connections"])
    load_model(tmp_path, diagram)
    y = runner.run(tmp_path / "project").variables
    assert_allclose(y["Body3_z"], y["Body2_z"], atol=1e-11, rtol=0)
    assert_allclose(y["ContactForce1_gap"], y["Body2_z"] - .43, atol=1e-11)
    assert y["ContactForce1_fn"][0] == 0
    assert y["ContactForce1_fn"].max() > 100
    assert_allclose(y["ContactForce1_gap"].min(), -.01371, atol=.00002)


def test_straight_four_bar_fails_at_assembly_even_if_initial_speeds_are_zero(tmp_path):
    diagram = four_bar()
    for block in diagram["blocks"]:
        if block["type"] == "Revolute":
            block["initial"]["phi"] = 0
        if block["name"] == "FixedTranslation2":
            block["parameters"]["offset_x"] = 2.2
    load_model(tmp_path, diagram)
    with pytest.raises(ValueError, match="Revolute4"):
        runner.run(tmp_path / "project")


def test_unassembled_straight_chain_can_bend_to_close(tmp_path):
    diagram = four_bar()
    for block in diagram["blocks"]:
        block.pop("initial", None)
    diagram["settings"].update(end_time=.01)
    load_model(tmp_path, diagram)
    y = runner.run(tmp_path / "project").variables
    assert_allclose(y["Body3_x"] + .6 *
                    np.cos(y["Revolute4_phi"]), 1, atol=1e-10, rtol=0)
    assert_allclose(y["Body3_z"] - .6 *
                    np.sin(y["Revolute4_phi"]), 1, atol=1e-10, rtol=0)
