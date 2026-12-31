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
    assert [b["name"] for b in data["blocks"] if b["type"] == "ContactForce"] == ["Traction"]
    if not shutil.which("cmake"):
        data["settings"]["simulation_mode"] = "numba"
    ProjectStore(tmp_path).create("", "elevator", data)
    result = runner.run(tmp_path / "elevator")
    t, y = result.time, result.variables
    assert_allclose(t[-1], 6.)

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
    for node, displacement in [(0, car), (21, weight)]:
        z = y[f"Cable.node{node}_z"]
        assert_allclose(z - z[0], displacement, atol=1e-12)

    # A material point initially at the crown travels around the pulley and back.
    assert y["Traction_fn"].min() > 0
    assert y["Traction_ft"].max() > 100
    assert y["Axle_w"].max() > 1 and y["Axle_w"].min() < -1
    crown = y["Cable.node13_x"]
    assert_allclose(crown[[0, -1]], 0., atol=.03)
    assert crown[np.searchsorted(t, 3.)] > .7
    assert y["Cable.node7_z"].max() > 4.5
