"""Thrust at a moving nozzle, including frame reactions and playback."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.app import create_mechanism_app
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import runner
from tests.support.circuits import circuit


def _jet(reverse=False):
    a, b = ("frame_b", "frame_a") if reverse else ("frame_a", "frame_b")
    data = circuit("Body1", "Body2", "JetForce1", "GRes1", "GRes2", "FixedTranslation1",
                   "MBS1", "MBS2", "MBS3", wires=[
                       ("JetForce1.A", "GRes1.A"), ("JetForce1.B", "GRes2.A"),
                       ("JetForce1." + a, "MBS1.n"), ("MBS1.p",
                                                      "FixedTranslation1.frame_b"),
                       ("FixedTranslation1.frame_a",
                        "MBS2.p"), ("MBS2.n", "Body1.frame_a"),
                       ("JetForce1." + b, "MBS3.n"), ("MBS3.p", "Body2.frame_a"),
                   ])
    data["settings"].update(end_time=.05, gravity=0)
    body, nozzle, jet, inlet, _, mount = data["blocks"][:6]
    inlet["parameters"]["pressure"] = 250000
    jet["parameters"].update(area=.00004, nx=2, ny=0, nz=0, intakeDrag=1)
    # Place both centres of mass on the body origin, with the nozzle force
    # half a metre off centre. The total mass is 4 kg and Izz is 1 kg m².
    mount["parameters"]["offset_y"] = .5
    body["parameters"].update(m=3, r_CM_x=0, r_CM_y=0,
                              r_CM_z=0, I_11=.5, I_22=.5, I_33=.5)
    nozzle["parameters"].update(
        m=1, r_CM_x=0, r_CM_y=-.5, r_CM_z=0, I_11=.5, I_22=.5, I_33=.5)
    body["initial"] = dict(vx=3, vz=1, wz=2)
    return data


@pytest.mark.parametrize("reverse", [False, True])
def test_probes_measure_thrust_split_and_moment_on_rotating_mount(tmp_path, reverse):
    data = _jet(reverse)
    # Check observations between communication instants as well as at step ends.
    data["settings"].update(
        solver="rk45", time_step=.01, output_interval=.0025)
    ProjectStore(tmp_path).create("", "jet", data)
    result = runner.run(tmp_path / "jet")
    t, y = result.time, result.variables
    force = y["JetForce1_thrust"][0] - 1
    assert force > 0
    assert_allclose(y["JetForce1_f"], force)
    angle = 2 * t - .25 * force * t**2
    assert_allclose(y["Body1_wz"], 2 - .5 * force * t)
    assert_allclose(y["Body2_wz"], y["Body1_wz"])
    assert_allclose(y["Body1_vz"], 1)
    # The probes on either side of the jet face into the block. Both see
    # the external thrust split between the two masses in a 3:1 ratio.
    for axis, component in zip("xyz", (force * np.cos(angle), force * np.sin(angle), 0), strict=True):
        assert_allclose(y["JetForce1_f" + axis], component, atol=1e-10)
        assert_allclose(y["MBS1_f" + axis], -.75 * component, atol=1e-10)
        assert_allclose(y["MBS3_f" + axis], -.25 * component, atol=1e-10)
        assert_allclose(y["MBS2_f" + axis], .75 * component, atol=1e-10)
    assert_allclose(y["MBS2_tz"], -.25 * force)
    assert_allclose(y["MBS2_power"], -y["MBS1_power"])
    power = sum(y["JetForce1_f" + a] * y["MBS1_v" + a] for a in "xyz")
    assert_allclose(power, -y["MBS1_power"] - y["MBS3_power"])


def test_intake_and_nozzle_load_the_same_body_once_without_a_controller(tmp_path):
    data = circuit("GRes1", "IntakeDrag1", "JetForce1", "GRes2", "Body1", "MBS1", "MBS2", wires=[
        ("GRes1.A", "IntakeDrag1.A"), ("IntakeDrag1.B", "JetForce1.A"),
        ("JetForce1.B", "GRes2.A"), ("IntakeDrag1.frame_b", "MBS1.p"),
        ("MBS1.n", "Body1.frame_a"), ("JetForce1.frame_a", "MBS2.p"),
        ("MBS2.n", "Body1.frame_a"),
    ])
    data["settings"].update(gravity=0, time_step=.005, end_time=.2)
    data["blocks"][0]["parameters"]["pressure"] = 250000
    body = data["blocks"][4]
    body["parameters"].update(m=3, r_CM_x=0, r_CM_y=0, r_CM_z=0)
    body["initial"] = dict(vx=100)
    store = ProjectStore(tmp_path)
    store.create("", "engine", data)
    result = runner.run(tmp_path / "engine")
    y = result.variables
    flow, thrust = y["JetForce1_mA"][0], y["JetForce1_thrust"][0]
    assert flow > 0 and thrust > 0
    # With fixed boundary states the exact solution of m dv/dt = T - q v
    # tends to T/q. The two probes see the separate loads at their mounts.
    speed = thrust / flow + (100 - thrust / flow) * \
        np.exp(-flow * result.time / 3)
    assert_allclose(y["Body1_vx"], speed)
    assert_allclose(y["IntakeDrag1_mA"], flow)
    assert_allclose(y["MBS1_fx"], -flow * speed)
    assert_allclose(y["MBS2_fx"], thrust)
    scene = create_mechanism_app(
        store, build=False).test_client().get("/api/mechanism").json
    assert {s["type"] for s in scene["sources"]} == {"IntakeDrag", "JetForce"}
    for source, values in zip(scene["sources"], scene["sourceVectors"], strict=True):
        force = -flow * speed if source["type"] == "IntakeDrag" else thrust
        assert_allclose(values[::3], force)


def test_force_marker_tracks_rotating_nozzle_and_recorded_world_force(tmp_path):
    store = ProjectStore(tmp_path)
    store.create("", "jet", _jet())
    client = create_mechanism_app(store, build=False).test_client()
    preview = client.get("/api/mechanism").json
    assert preview["joints"] == []
    source, = preview["sources"]
    assert source["type"] == "JetForce"
    assert_allclose(source["position"], [0, .5, 0])
    assert_allclose(source["vector"], [0, 0, 0])

    result = runner.run(tmp_path / "jet")
    scene = client.get("/api/mechanism").json
    y = result.variables
    force = np.column_stack([y["JetForce1_f" + a] for a in "xyz"])
    nozzle = np.column_stack([y["Body2_" + a]
                             for a in ("x", "y", "z", "qw", "qx", "qy", "qz")])
    poses = np.reshape(scene["sourceFrames"][0], (-1, 7))
    assert_allclose(poses, nozzle)
    assert_allclose(scene["sourceVectors"][0], force.ravel())
    raw = client.get("/api/mechanism/playback", query_string=dict(
        path="jet", revision=scene["revision"], offset=0))
    samples = np.frombuffer(raw.data, dtype="<f8").reshape(
        len(result.time), -1)
    assert_allclose(samples[:, -10:-3], poses)
    assert_allclose(samples[:, -3:], force)
