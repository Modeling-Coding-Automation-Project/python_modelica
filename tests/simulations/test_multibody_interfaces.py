"""The two sides of a mechanical interface share motion, effort and power."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.simulations import runner
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import generate, load_model, solve


def simulate(tmp_path, data):
    model = load_model(tmp_path, data)
    generate(model)
    direct = solve(model, SimulationSettings(**data["settings"]))
    recorded = runner.run(tmp_path / "project")
    assert recorded.variables.keys() == direct.variables.keys()
    for key, values in recorded.variables.items():
        assert not key.endswith("_transfer")
        assert_allclose(values, direct.variables[key], atol=1e-11, err_msg=key)
    return recorded.time, recorded.variables


@pytest.mark.parametrize("method", ["euler", "rk4", "rk45", "radau"])
def test_force_accelerates_both_masses_and_gravity_loads_the_flange(tmp_path, method):
    data = circuit("TInterface1", "M1", "F1", "Body1", "Fixed1", "Ref1", wires=[
        ("M1.p", "TInterface1.p"), ("F1.p", "M1.n"), ("F1.n", "Ref1.p"),
        ("Ref1.p", "TInterface1.n"), ("Fixed1.frame_b", "TInterface1.frame_a"),
        ("TInterface1.frame_b", "Body1.frame_a"),
    ])
    data["settings"].update(solver=method, time_step=.01,
                            end_time=.1, gravity=10)
    port, mass, force, body = data["blocks"][:4]
    port.update(parameters=dict(nx=0, ny=0, nz=2), initial=dict(s=.2, v=.5))
    mass["parameters"]["m"] = 1
    body["parameters"]["m"] = 2
    force["parameters"]["F"] = 26
    t, y = simulate(tmp_path, data)
    # a = (26 - 2*10)/(1+2) = 2 m/s²; 24 N is transmitted to Body1.
    assert_allclose(y["TInterface1_f"], 24)
    assert_allclose(y["M1_f"], 2)
    assert_allclose(y["Body1_vz"], .5 + 2 * t)
    assert_allclose(y["Body1_z"], .2 + .5 * t + t *
                    (t - (.01 if method == "euler" else 0)))
    assert_allclose(y["TInterface1_v"], y["Body1_vz"])
    assert_allclose(y["M1_s"], y["Body1_z"])
    assert_allclose(y["Body1_x"], 0, atol=1e-12)


@pytest.mark.parametrize("solver,delay", [("rk4", 0), ("rk4", 1), ("radau", 0)])
def test_static_friction_balances_transmitted_drive_force(tmp_path, solver, delay):
    data = circuit("TInterface1", "M1", "F1", "Body1", "Fixed1", "Ref1",
                   "ContactForce1", "Fixed2", "FixedTranslation1", "MBS1", wires=[
                       ("M1.p", "TInterface1.p"), ("F1.p",
                                                   "M1.n"), ("F1.n", "Ref1.p"),
                       ("Ref1.p", "TInterface1.n"), ("Fixed1.frame_b",
                                                     "TInterface1.frame_a"),
                       ("TInterface1.frame_b", "FixedTranslation1.frame_a"), (
                           "FixedTranslation1.frame_b", "Body1.frame_a"),
                       ("Body1.frame_a", "MBS1.p"), ("MBS1.n",
                                                     "ContactForce1.frame_a"),
                       ("Fixed2.frame_b", "ContactForce1.frame_b"),
                   ])
    data["settings"].update(
        solver=solver, time_step=.001, end_time=.01, gravity=10)
    port, _, force, _, _, _, contact, _, offset, _ = data["blocks"]
    port["parameters"].update(nx=1, ny=0, nz=0, delaySteps=delay)
    force["parameters"]["F"] = 3
    offset["parameters"].update(offset_x=0., offset_y=0., offset_z=-.00025)
    contact["parameters"].update(k=10000., v_static=.001, mu_static=.5)
    _, y = simulate(tmp_path, data)
    assert_allclose(y["ContactForce1_fn"], 10.)
    assert_allclose(y["ContactForce1_fx"][:delay], 0., atol=1e-10)
    assert_allclose(y["ContactForce1_fx"][delay:], -3.)
    assert_allclose(y["MBS1_fx"], -y["ContactForce1_fx"], atol=1e-10)
    assert_allclose(y["Body1_vx"], 0., atol=1e-12)
    assert_allclose(y["M1_s"], 0., atol=1e-12)


def test_prescribed_slow_motion_requires_the_limiting_friction_force(tmp_path):
    data = circuit("TInterface1", "Vel1", "Ref1", "Body1", "ContactForce1", "Fixed1", "FixedTranslation1",
                   wires=[
                       ("Vel1.p", "TInterface1.p"), ("Vel1.n",
                                                     "TInterface1.n"), ("Vel1.n", "Ref1.p"),
                       ("TInterface1.frame_b", "FixedTranslation1.frame_a"), (
                           "FixedTranslation1.frame_b", "Body1.frame_a"),
                       ("Body1.frame_a", "ContactForce1.frame_a"), ("Fixed1.frame_b",
                                                                    "ContactForce1.frame_b"),
                   ])
    data["settings"].update(time_step=.001, end_time=.005)
    port, drive, _, _, contact, _, offset = data["blocks"]
    port["parameters"].update(nx=1, ny=0, nz=0)
    drive["parameters"]["v0"] = .0005
    offset["parameters"].update(offset_x=0., offset_y=0., offset_z=-.00025)
    contact["parameters"].update(k=10000., v_static=.001, mu_static=.5)
    _, y = simulate(tmp_path, data)
    assert_allclose(y["Body1_vx"], .0005)
    assert_allclose(y["ContactForce1_fx"], -5.)
    assert_allclose(y["TInterface1_f"], 5.)


def test_prescribed_speed_reflects_external_load_and_supports_subsystems(tmp_path):
    data = circuit()
    child = circuit("Vel1", "TInterface1", "WorldForce1", "Body1", "Ref1", wires=[
        ("Vel1.p", "TInterface1.p"), ("Vel1.n",
                                      "TInterface1.n"), ("Vel1.n", "Ref1.p"),
        ("Body1.frame_a", "TInterface1.frame_b"), ("WorldForce1.frame_b", "Body1.frame_a"),
    ])
    del child["settings"]
    data["blocks"].append(dict(id="stage", type="Subsystem", name="Stage", x=0, y=0,
                               parameters={}, diagram=child, rotation=0, flipped=True))
    data["settings"].update(time_step=.01, end_time=.1)
    child["blocks"][0]["parameters"]["v0"] = 1.5
    child["blocks"][2]["parameters"]["fx"] = -7
    t, y = simulate(tmp_path, data)
    assert_allclose(y["Stage.TInterface1_f"], 7)
    assert_allclose(y["Stage.Vel1_f"], -7)
    assert_allclose(y["Stage.Body1_x"], 1.5 * t)
    assert_allclose(y["Stage.Body1_vx"], 1.5)


def test_short_circuited_dc_motor_and_rotating_body_conserve_energy(tmp_path):
    data = circuit("Motor1", "RInterface1", "Body1", "GND1", "RRef1", wires=[
        ("Motor1.p", "GND1.p"), ("Motor1.n",
                                 "GND1.p"), ("Motor1.support", "RRef1.p"),
        ("RInterface1.p", "Motor1.flange"), ("RInterface1.n", "RRef1.p"),
        ("RInterface1.frame_b", "Body1.frame_a"),
    ])
    data["settings"].update(time_step=.005, end_time=.4)
    motor, port, body = data["blocks"][:3]
    motor.update(parameters=dict(R=0, L=.25, k=2, J=3), initial=dict(i=4))
    port.update(flipped=True, rotation=90)
    body["parameters"].update(I_33=1, r_CM_x=0, r_CM_y=0)
    t, y = simulate(tmp_path, data)
    # J_total = 4, so w' = i/2, i' = -8w.
    assert_allclose(y["Motor1_i"], 4 * np.cos(2 * t), atol=1e-9)
    assert_allclose(y["RInterface1_w"], np.sin(2 * t), atol=1e-9)
    assert_allclose(y["Motor1_w"], y["Body1_wz"])
    assert_allclose(y["RInterface1_tau"], 2 * np.cos(2 * t), atol=1e-9)
    assert_allclose(y["RInterface1_tau"], -y["Motor1_tau"])
    assert_allclose(y["RInterface1_phi"], 2 *
                    np.arctan2(y["Body1_qz"], y["Body1_qw"]), atol=1e-12)
    assert_allclose(.125 * y["Motor1_i"]**2 + 2 *
                    y["Body1_wz"]**2, 2, atol=1e-9, rtol=0)


def test_two_interfaces_on_a_shared_shaft_distribute_torque(tmp_path):
    data = circuit("RInterface1", "RInterface2", "Torque1", "Body1", "Body2", "RRef1", wires=[
        ("Torque1.p", "RInterface1.p"), ("Torque1.p", "RInterface2.p"),
        ("Torque1.n", "RRef1.p"), ("RRef1.p",
                                   "RInterface1.n"), ("RRef1.p", "RInterface2.n"),
        ("RInterface1.frame_b", "Body1.frame_a"), ("RInterface2.frame_b", "Body2.frame_a"),
    ])
    data["settings"].update(time_step=.01, end_time=.1)
    data["blocks"][2]["parameters"]["tau0"] = 8
    for body, inertia in zip(data["blocks"][3:5], (1, 3)):
        body["parameters"].update(r_CM_x=0, r_CM_y=0, I_33=inertia)
    t, y = simulate(tmp_path, data)
    assert_allclose(y["Body1_wz"], 2 * t)
    assert_allclose(y["Body2_wz"], 2 * t)
    assert_allclose(y["RInterface1_tau"], 2)
    assert_allclose(y["RInterface2_tau"], 6)


def test_controller_changes_torque_at_the_current_sample(tmp_path):
    data = circuit("Torque1", "RInterface1", "Body1", "RRef1", wires=[
        ("Torque1.p", "RInterface1.p"), ("Torque1.n", "RRef1.p"),
        ("RInterface1.n", "RRef1.p"), ("RInterface1.frame_b", "Body1.frame_a"),
    ])
    data["settings"].update(time_step=.01, end_time=.05, gravity=0)
    source, port, body = data["blocks"][:3]
    source["controller"] = {"write": ["tau0"]}
    port["controller"] = {"read": ["w", "tau"]}
    body["parameters"].update(I_22=2, r_CM_x=0, r_CM_z=0)
    port["parameters"].update(ny=-1, nz=0)
    data["controller_code"] = """
        assert RInterface1_tau > 0
        Torque1_tau0 = 4 - RInterface1_w
    """
    load_model(tmp_path, data)
    y = runner.run(tmp_path / "project").variables
    speed = y["RInterface1_w"]
    assert_allclose(speed, -y["Body1_wy"])
    assert_allclose(y["RInterface1_tau"], 4 - speed)
    assert_allclose(y["Torque1_tau0"], 4 - speed)
    assert_allclose(np.diff(speed), .005 * (4 - speed[:-1]))


@pytest.mark.parametrize("port", ["TInterface1", "RInterface1"])
def test_axis_must_be_nonzero_and_is_not_writable(port):
    data = circuit(port)
    block = data["blocks"][0]
    block["controller"] = {"write": ["nx"]}
    with pytest.raises(ValueError, match=port):
        validate_diagram(data)
    del block["controller"]
    block["parameters"] = dict(nx=0, ny=0, nz=0)
    with pytest.raises(ValueError, match=port):
        validate_diagram(data)
