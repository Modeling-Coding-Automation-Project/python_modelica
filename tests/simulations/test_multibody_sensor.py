"""Power and relative position across an ideal multibody frame cut."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations import runner
from src.python_modelica.simulations.multibody import MultibodySystem
from tests.support.circuits import circuit
from tests.support.models import load_model
from tests.simulations.test_multibody import part
from tests.simulations.test_multibody_interfaces import simulate


def test_series_probes_do_not_change_motion_and_measure_opposite_power(tmp_path):
    data = circuit("WorldForce1", "WorldTorque1", "Body1", "Body2", "Fixed1", "MBS1", "MBS2", wires=[
        ("WorldForce1.frame_b", "MBS1.p"), ("WorldTorque1.frame_b", "MBS1.p"),
        ("MBS1.n", "MBS2.n"), ("MBS2.p", "Body1.frame_a"),
        ("MBS1.ref", "Body2.frame_a"), ("Body2.frame_a", "Fixed1.frame_b"),
    ])
    data["settings"].update(time_step=.01, end_time=.05, gravity=0)
    force, torque, body, reference = data["blocks"][:4]
    force["parameters"]["fx"] = 4.
    torque["parameters"]["tz"] = 5.
    body["initial"] = dict(x=4, y=5, z=6, vx=1, wz=1)
    reference["initial"] = dict(x=1, y=1, z=6)
    _, y = simulate(tmp_path, data)
    assert_allclose(y["MBS1_fx"], 4)
    assert_allclose(y["MBS1_tz"], 5)
    assert_allclose(y["MBS1_vx"], y["Body1_vx"])
    assert_allclose(y["MBS1_wz"], y["Body1_wz"])
    assert_allclose(y["MBS1_power"], 4 * y["Body1_vx"] + 5 * y["Body1_wz"])
    assert_allclose(y["MBS2_power"], -y["MBS1_power"])
    for axis in "xyz":
        assert_allclose(y["MBS1_d" + axis],
                        y["Body1_" + axis] - y["Body2_" + axis])
        assert_allclose(y["MBS2_d" + axis], y["Body1_" + axis])
    assert_allclose(y["MBS1_distance"][0], 5)

    plain = circuit("WorldForce1", "WorldTorque1", "Body1", "Body2", "Fixed1", wires=[
        ("WorldForce1.frame_b", "Body1.frame_a"), ("WorldTorque1.frame_b", "Body1.frame_a"),
        ("Body2.frame_a", "Fixed1.frame_b"),
    ])
    plain.update(settings=data["settings"], blocks=data["blocks"][:5])
    _, baseline = simulate(tmp_path / "plain", plain)
    for name in baseline:
        np.testing.assert_array_equal(y[name], baseline[name])


def test_stationary_support_transmits_weight_and_shifted_moment(tmp_path):
    data = circuit("MBS1", "Fixed1", "Body1", "FixedTranslation1", wires=[
        ("Fixed1.frame_b", "MBS1.n"), ("MBS1.p", "FixedTranslation1.frame_a"),
        ("FixedTranslation1.frame_b", "Body1.frame_a"), ("MBS1.ref", "Body1.frame_a"),
    ])
    data["blocks"][3]["parameters"]["offset_x"] = 1.
    data["settings"].update(end_time=.002, gravity=10)
    _, y = simulate(tmp_path, data)
    # The default center of mass lies at (1.5, 0.5, 0.5) relative to the support.
    assert_allclose(y["MBS1_fz"], -10)
    assert_allclose(y["MBS1_tx"], -5)
    assert_allclose(y["MBS1_ty"], 15)
    assert_allclose(y["MBS1_dx"], -1)
    assert_allclose(y["MBS1_power"], 0)


def test_controller_reads_power_and_measures_current_source_command(tmp_path):
    data = circuit("MBS1", "WorldForce1", "Body1", wires=[
        ("WorldForce1.frame_b", "MBS1.p"), ("MBS1.n", "Body1.frame_a"),
    ])
    sensor, source, body = data["blocks"]
    data["settings"].update(time_step=.01, end_time=.05, gravity=0)
    body["parameters"].update(m=1, r_CM_x=0, r_CM_y=0, r_CM_z=0)
    body["initial"] = dict(vx=1)
    sensor["controller"] = {"read": ["power", "fx", "vx", "distance"]}
    source["controller"] = {"write": ["fx"]}
    data["controller_code"] = """
        assert abs(MBS1_power - MBS1_fx*MBS1_vx) < 1.e-10
        WorldForce1_fx = 4 - MBS1_distance
    """
    load_model(tmp_path, data)
    y = runner.run(tmp_path / "project").variables
    assert_allclose(y["MBS1_fx"], 4 - y["Body1_x"])
    assert_allclose(y["MBS1_fx"], y["WorldForce1_fx"])
    assert_allclose(y["MBS1_power"], y["MBS1_fx"] * y["Body1_vx"])


@pytest.mark.parametrize("steps", [0, 1])
@pytest.mark.parametrize("solver", ["rk4", "rk45"])
def test_probe_reuses_coupled_acceleration_with_and_without_delay(tmp_path, steps, solver):
    data = circuit("TInterface1", "F1", "Body1", "Fixed1", "Ref1", "MBS1", wires=[
        ("F1.p", "TInterface1.p"), ("F1.n", "Ref1.p"), ("Ref1.p", "TInterface1.n"),
        ("Fixed1.frame_b", "TInterface1.frame_a"), ("TInterface1.frame_b", "MBS1.p"),
        ("MBS1.n", "Body1.frame_a"), ("MBS1.ref", "Fixed1.frame_b"),
    ])
    data["settings"].update(time_step=.01, end_time=.05,
                            gravity=0, solver=solver, output_interval=.0025)
    port, force, body = data["blocks"][:3]
    port["parameters"]["delaySteps"] = steps
    body["parameters"]["m"] = 2
    force["parameters"]["F"] = 26
    t, y = simulate(tmp_path, data)
    assert_allclose(y["MBS1_fx"], np.where(t < steps * .01, 0., 26.))
    assert_allclose(y["MBS1_power"], y["MBS1_fx"] * y["Body1_vx"])
    assert_allclose(y["MBS1_dx"], y["Body1_x"])


def test_contact_force_is_resolved_at_the_sensed_position(tmp_path):
    data = circuit("Body1", "ContactForce1", "Fixed1", "MBS1", wires=[
        ("Body1.frame_a", "MBS1.p"), ("MBS1.n", "ContactForce1.frame_a"),
        ("ContactForce1.frame_b", "Fixed1.frame_b"),
    ])
    data["blocks"][0]["initial"] = dict(z=-.001, vz=-1)
    data["settings"].update(end_time=.002, gravity=0)
    _, y = simulate(tmp_path, data)
    # Four contact points share the load, centered half a meter from each axis.
    assert_allclose(y["MBS1_fz"][0], -440)
    assert_allclose(y["MBS1_tx"][0], -220)
    assert_allclose(y["MBS1_ty"][0], 220)
    assert_allclose(y["MBS1_power"][0], 440)


def test_cut_joint_reactions_contribute_to_support_load():
    # Two ball joints at x=0 and x=1. The second prevents rotation about Y.
    parts = [part("Fixed", 1), part("FixedTranslation", 2, parent=1, offset_x=1),
             part("Spherical", 3, parent=1, name="BallA"),
             part("Spherical", 2, parent=3, name="BallB", offset_x=1),
             part("Body", 3), part("WorldTorque", 3, ty=5)]
    probe = dict(name="Probe", type="MultiBodySensor", node=2, ref=None,
                 downstream=[("BallB", "frame_b")])
    y = MultibodySystem(parts + [probe], 0).sample()
    assert_allclose(y["Probe_fz"], 5)
    assert_allclose(y["Probe_power"], 0)


def test_standalone_probe_measures_one_branch_with_held_inputs():
    probe = dict(name="Probe", type="MultiBodySensor", node=1, ref=None,
                 downstream=[("Payload", "frame_a")])
    parts = [part("WorldForce", 1), part("Body", 1, m=1, name="Base"),
             part("Body", 1, m=2, name="Payload"), probe]
    model = MultibodySystem(parts, 0)
    model.step(.1, "rk4", {"WorldForce_fx": 9})
    y = model.sample()
    # The masses share acceleration. Only the load on the 2 kg branch is sensed.
    assert_allclose(y["Probe_fx"], 6)
    assert_allclose(y["Probe_power"], 1.8)
