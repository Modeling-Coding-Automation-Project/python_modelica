"""The hoist drives the suspended masses through contact with the rope."""

import shutil

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.app import _load_example
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import runner


def test_elevator_traction_lifts_stops_and_returns(tmp_path):
    data = _load_example("elevator")
    assert [b["name"] for b in data["blocks"] if b["type"] == "FlexibleBeam"] == ["Cable"]
    assert [b["name"] for b in data["blocks"] if b["type"] == "ContactForce"] == ["Traction", "Deflection"]
    blocks = {b["name"]: b for b in data["blocks"]}
    assert blocks["Idler"]["type"] == "Revolute"
    for name, diameter in [("Pulley", .6392779557), ("Deflector", .4639230825)]:
        assert blocks[name]["type"] == "Body"
        body = blocks[name]["parameters"]
        assert body["shape"] == 1
        assert_allclose([body["lengthX"], body["lengthY"]], diameter)
        assert_allclose(body["I_33"], body["m"] * diameter**2 / 8)
    cable = blocks["Cable"]["parameters"]
    assert len(cable["initialRotations"]) == cable["elements"] == 24
    assert [cable[k] for k in ("length", "massPerLength", "EA", "GA1", "GA2", "EI1", "EI2", "damping")] == [
        7.003, 3, 85000, 3000, 3000, .32, .32, .00055]
    if not shutil.which("cmake"):
        data["settings"]["simulation_mode"] = "numba"
    ProjectStore(tmp_path).create("", "elevator", data)
    result = runner.run(tmp_path / "elevator")
    t, y = result.time, result.variables
    assert_allclose(t[-1], 6.)
    assert_allclose(np.diff(t), .002)
    assert all(np.isfinite(values).all() for values in y.values())

    # Check the bodies themselves, including the dwell and return to the lower landing.
    car = y["Cabin.Car_z"] - y["Cabin.Car_z"][0]
    weight = y["Ballast.Counterweight_z"] - y["Ballast.Counterweight_z"][0]
    assert y["Cable_fz"].min() > 0
    assert_allclose(car[t < .45], 0., atol=.002)
    assert_allclose(weight[t < .45], 0., atol=.002)
    assert_allclose(car, y["controller_log:Target"], atol=.02)
    assert_allclose(car[(t >= 2.75) & (t <= 3.25)], 1.3, atol=.01)
    assert_allclose(car[-1], 0., atol=.01)
    assert_allclose(car + weight, 0., atol=.01)
    for node, displacement in [(0, car), (cable["elements"], weight)]:
        z = y[f"Cable.node{node}_z"]
        assert_allclose(z - z[0], displacement, atol=1e-12)

    # A material point near the crown travels around the pulley and back.
    assert y["Traction_fn"].min() > 0
    assert y["Traction_ft"].max() > 100
    assert y["Axle_w"].max() > 1 and y["Axle_w"].min() < -1
    crown = y["Cable.node13_x"] - blocks["Bearing"]["parameters"]["offset_x"]
    assert y["Cable.node13_z"][0] == max(y[f"Cable.node{i}_z"][0] for i in range(cable["elements"] + 1))
    assert abs(crown[0]) < cable["length"] / (2 * cable["elements"])
    assert_allclose(crown[-1], crown[0], atol=.03)
    assert crown[np.searchsorted(t, 3.)] > .7
    assert y["Cable.node8_z"].max() > 5.

    # The idler is driven by contact alone. The wrap migrates to new nodes as
    # the rope travels. Neither sheave is kinematically tied to the car.
    assert y["Deflection_fn"].min() > 0
    assert y["Deflection_ft"].max() > 10
    assert y["Idler_w"].max() > 2 and y["Idler_w"].min() < -2
    pitch_radius = blocks["Deflector"]["parameters"]["lengthX"]/2 + cable["radius"]
    assert_allclose(y["Idler_phi"][np.searchsorted(t, 3.)] * pitch_radius, 1.3, atol=.05)
    assert abs(y["Idler_phi"][-1]) < .2
    assert y["Cable.node21_z"][0] - y["Cable.node21_z"][np.searchsorted(t, 3.)] > 1.2
