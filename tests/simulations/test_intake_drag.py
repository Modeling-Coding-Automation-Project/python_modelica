"""Inlet momentum, point velocity and ideal gas through-flow at a moving intake."""

from math import sqrt

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks import gas_properties
from src.python_modelica.i18n import tr
from tests.simulations.test_multibody_interfaces import simulate
from tests.support.circuits import circuit
from tests.support.models import load_model


def _intake(*parts, wires=()):
    d = circuit("GRes1", "IntakeDrag1", "GFlow1", "GRes2", "Body1", *parts, wires=[
        ("GRes1.A", "IntakeDrag1.A"), ("IntakeDrag1.B",
                                       "GFlow1.A"), ("GFlow1.B", "GRes2.A"),
        *wires])
    d["settings"].update(gravity=0, time_step=.01, end_time=.2)
    source, _, flow, sink, body = d["blocks"][:5]
    source["parameters"].update(pressure=110000, temperature=300)
    sink["parameters"].update(pressure=150000, temperature=450)
    flow["parameters"]["massFlowRate"] = 2
    body["parameters"].update(m=3, r_CM_x=0, r_CM_y=0, r_CM_z=0)
    return d


def test_two_attached_bodies_slow_toward_world_wind(tmp_path):
    d = _intake("Body2", wires=[
        ("Body1.frame_a", "IntakeDrag1.frame_a"), ("Body2.frame_a", "IntakeDrag1.frame_b")])
    d["blocks"][1]["parameters"].update(windX=4, windY=1, windZ=-2)
    # Local +X points along world +Y. A tailwind gives negative axial drag.
    d["blocks"][4]["initial"] = dict(
        qw=sqrt(.5), qz=sqrt(.5), vx=7, vy=-3, vz=1)
    d["blocks"][5]["parameters"].update(m=1, r_CM_x=0, r_CM_y=0, r_CM_z=0)
    t, y = simulate(tmp_path, d)
    # The pair has mass 4 kg and captures 2 kg/s. Airspeed decays exponentially.
    decay = np.exp(-.5 * t)
    for axis, wind, relative in zip("xyz", (4, 1, -2), (3, -4, 3), strict=True):
        assert_allclose(y["IntakeDrag1_f" + axis], -2 * relative * decay)
        for body in ("Body1", "Body2"):
            assert_allclose(y[body + "_v" + axis], wind + relative * decay)
    assert_allclose(y["IntakeDrag1_speed"], sqrt(34) * decay)
    assert_allclose(y["IntakeDrag1_drag"], 2 * sqrt(34) * decay)
    assert_allclose(y["IntakeDrag1_axialDrag"], -8 * decay)


def test_rotating_offset_intake_brakes_a_stationary_hub(tmp_path):
    d = _intake("Fixed1", "Revolute1", "FixedTranslation1", wires=[
        ("Fixed1.frame_b", "Revolute1.frame_a"), ("Revolute1.frame_b", "Body1.frame_a"),
        ("Body1.frame_a", "FixedTranslation1.frame_a"),
        ("FixedTranslation1.frame_b", "IntakeDrag1.frame_b")])
    d["settings"].update(solver="rk45", output_interval=.0025)
    d["blocks"][4]["parameters"]["I_33"] = 1
    d["blocks"][6]["initial"] = dict(w=2)
    d["blocks"][7]["parameters"]["offset_y"] = .5
    t, y = simulate(tmp_path, d)
    # I*w' = -m_dot*r²*w, even though the body origin has no linear velocity.
    omega = 2 * np.exp(-.5 * t)
    angle = 4 * (1 - np.exp(-.5 * t))
    assert_allclose(y["Body1_vx"], 0)
    assert_allclose(y["Revolute1_w"], omega)
    assert_allclose(y["IntakeDrag1_speed"], .5 * omega)
    assert_allclose(y["IntakeDrag1_fx"], omega * np.cos(angle))
    assert_allclose(y["IntakeDrag1_fy"], omega * np.sin(angle), atol=1e-10)


def test_only_captured_branches_count_and_static_drag_is_zero(tmp_path):
    d = _intake("GFlow2", "GFlow3", wires=[
        ("IntakeDrag1.frame_a", "Body1.frame_a"),
        ("IntakeDrag1.B", "GFlow2.A"), ("GFlow2.B", "GRes2.A"),
        ("GRes1.A", "GFlow3.A"), ("GFlow3.B", "GRes2.A")])
    d["blocks"][5]["parameters"]["massFlowRate"] = 3
    d["blocks"][6]["parameters"]["massFlowRate"] = 4
    _, y = simulate(tmp_path, d)
    gas = gas_properties.get_fluid(gas_properties.defaults())
    assert_allclose(y["GRes1_mA"], -9)
    assert_allclose(y["IntakeDrag1_mA"], 5)
    assert_allclose(y["IntakeDrag1_mB"], -5)
    assert_allclose(y["IntakeDrag1_HA"], 5 * gas.h(300))
    assert_allclose(y["IntakeDrag1_HB"], -y["IntakeDrag1_HA"])
    for pin in "AB":
        assert_allclose(y["IntakeDrag1_p" + pin], 110000)
        assert_allclose(y["IntakeDrag1_T" + pin], 300)
    assert_allclose(y["IntakeDrag1_drag"], 0)
    assert_allclose(y["Body1_vx"], 0)


def test_depleting_gas_volume_updates_drag_at_every_integration_stage(tmp_path):
    d = circuit("GTank1", "IntakeDrag1", "GOrifice1", "GRes1", "Body1", wires=[
        ("GTank1.A", "IntakeDrag1.A"), ("IntakeDrag1.B", "GOrifice1.A"),
        ("GOrifice1.B", "GRes1.A"), ("IntakeDrag1.frame_a", "Body1.frame_a")])
    d["settings"].update(gravity=0, time_step=.001, end_time=.05)
    tank, _, _, _, body = d["blocks"]
    tank["initial"] = dict(P=3e5, T=450)
    body["parameters"].update(m=2, r_CM_x=0, r_CM_y=0, r_CM_z=0)
    body["initial"] = dict(vx=10)
    _, y = simulate(tmp_path, d)
    gas = gas_properties.get_fluid(gas_properties.defaults())
    mass = y["GTank1_P"] * tank["parameters"]["V"] / (gas.R * y["GTank1_T"])
    assert y["IntakeDrag1_mA"][0] > y["IntakeDrag1_mA"][-1] > 0
    assert_allclose(y["IntakeDrag1_mA"], -y["GTank1_mA"])
    # M_body * d(log(v)) = -m_dot * dt = d(m_tank).
    assert_allclose(y["Body1_vx"], 10 *
                    np.exp((mass - mass[0]) / 2), rtol=1e-9)


@pytest.mark.parametrize("flow", [0, -2])
def test_stopped_or_reversed_flow_does_not_create_thrust(tmp_path, flow):
    d = _intake(wires=[("IntakeDrag1.frame_a", "Body1.frame_a")])
    d["blocks"][2]["parameters"]["massFlowRate"] = flow
    d["blocks"][4]["initial"] = dict(vx=100)
    _, y = simulate(tmp_path, d)
    assert_allclose(y["IntakeDrag1_mA"], flow)
    assert_allclose(y["IntakeDrag1_HA"], -y["GFlow1_HB"])
    assert_allclose(y["IntakeDrag1_HB"], -y["IntakeDrag1_HA"])
    assert_allclose(y["IntakeDrag1_speed"], 100)
    assert_allclose(y["IntakeDrag1_drag"], 0)
    assert_allclose(y["Body1_vx"], 100)


def test_forward_drag_when_pressure_boundary_is_at_b(tmp_path):
    d = circuit("GRes1", "GFlow1", "IntakeDrag1", "GRes2", "Body1", wires=[
        ("GRes1.A", "GFlow1.A"), ("GFlow1.B", "IntakeDrag1.A"),
        ("IntakeDrag1.B", "GRes2.A"), ("IntakeDrag1.frame_b", "Body1.frame_a")])
    d["settings"].update(gravity=0, end_time=.02)
    source, flow, _, sink, body = d["blocks"]
    source["parameters"]["temperature"] = 300
    flow["parameters"]["massFlowRate"] = 2
    sink["parameters"].update(pressure=150000, temperature=450)
    body["parameters"].update(m=1, r_CM_x=0, r_CM_y=0, r_CM_z=0)
    body["initial"] = dict(vx=4)
    t, y = simulate(tmp_path, d)
    # Pressure propagates from B to A, mass and enthalpy flow from A to B.
    assert_allclose(y["IntakeDrag1_pA"], 150000)
    assert_allclose(y["IntakeDrag1_mA"], 2)
    assert_allclose(y["IntakeDrag1_HA"], -y["GFlow1_HB"])
    assert_allclose(y["IntakeDrag1_HB"], -y["GRes2_HA"])
    assert_allclose(y["IntakeDrag1_axialDrag"], 8 * np.exp(-2 * t))


@pytest.mark.parametrize("parts, wires", [
    ((), [("IntakeDrag1.A", "IntakeDrag1.B")]),
    (("IntakeDrag2",), [("IntakeDrag1.A", "IntakeDrag2.A"), ("IntakeDrag1.B", "IntakeDrag2.B"),
                        ("IntakeDrag2.frame_a", "Body1.frame_a")]),
])
def test_bypass_or_parallel_ideal_intakes_have_indeterminate_flow(tmp_path, parts, wires):
    d = _intake(
        *parts, wires=[*wires, ("IntakeDrag1.frame_a", "Body1.frame_a")])
    model = load_model(tmp_path, d)
    with pytest.raises(ValueError) as error:
        model.generate()
    assert str(error.value) == tr("server.gasIntakeLoop")
