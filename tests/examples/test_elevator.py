"""The hoist drives the suspended masses through contact with the rope."""

import shutil

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.app import _load_example
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import runner


def test_elevator_traction_lifts_stops_and_returns(tmp_path):
    data = _load_example("elevator")
    assert [b["name"] for b in data["blocks"]
            if b["type"] == "FlexibleBeam"] == ["Cable"]
    assert [b["name"] for b in data["blocks"] if b["type"]
            == "ContactForce"] == ["Traction", "Deflection"]
    blocks = {b["name"]: b for b in data["blocks"]}
    assert blocks["Idler"]["type"] == "Revolute"
    for name, diameter in [("Pulley", .6392779557), ("Deflector", .4639230825)]:
        assert blocks[name]["type"] == "Body"
        body = blocks[name]["parameters"]
        assert body["shape"] == 1
        assert_allclose([body["lengthX"], body["lengthY"]], diameter)
        assert_allclose(body["I_33"], body["m"] * diameter**2 / 8)
    cable = blocks["Cable"]["parameters"]
    assert len(cable["initialRotations"]) == len(
        cable["initialStrains"]) == cable["elements"] == 30
    assert cable["radius"] == .02
    assert cable["massPerLength"] == 1
    if not shutil.which("cmake"):
        data["settings"]["simulation_mode"] = "numba"
    ProjectStore(tmp_path).create("", "elevator", data)
    result = runner.run(tmp_path / "elevator")
    t, y = result.time, result.variables
    assert_allclose(t[-1], 6.)
    assert_allclose(np.diff(t), .001)
    assert all(np.isfinite(values).all() for values in y.values())

    # The initial tension supports the car and both sheaves are free to
    # turn. No drive effort should be needed to prevent motion or vibration.
    rest = t <= .45
    assert_allclose(y["Machine_tau0"][rest], 0., atol=0.)
    for key in ("Axle_phi", "Idler_phi", "Axle_w", "Idler_w"):
        assert_allclose(y[key][rest], 0., atol=1e-8)
    for i in range(cable["elements"] + 1):
        for field in ("vx", "vy", "vz", "wx", "wy", "wz"):
            assert_allclose(y[f"Cable.node{i}_{field}"][rest], 0., atol=1e-7)
    for key in ("Traction_fn", "Deflection_fn", "Cable_fz"):
        assert_allclose(y[key][rest], y[key][0], rtol=1e-8)
    end_mass = cable["massPerLength"] * \
        cable["length"] / (2 * cable["elements"])
    assert_allclose(y["Cable_fz"][0], (65 + end_mass) *
                    data["settings"]["gravity"], atol=1e-6)

    # Check the bodies themselves, including the dwell and return to the lower landing.
    car = y["Cabin.Car_z"] - y["Cabin.Car_z"][0]
    weight = y["Ballast.Counterweight_z"] - y["Ballast.Counterweight_z"][0]
    assert y["Cable_fz"].min() > 0
    assert_allclose(car[rest], 0., atol=1e-9)
    assert_allclose(weight[rest], 0., atol=1e-9)
    assert_allclose(car, y["controller_log:Target"], atol=.01)
    assert_allclose(car[(t >= 2.75) & (t <= 3.25)], 1.3, atol=.005)
    assert_allclose(car[-1], 0., atol=.002)
    assert_allclose(car + weight, 0., atol=.01)
    for node, displacement in [(0, car), (cable["elements"], weight)]:
        z = y[f"Cable.node{node}_z"]
        assert_allclose(z - z[0], displacement, atol=1e-12)

    # A material point near the crown travels around the pulley and back.
    assert y["Traction_fn"].min() > 0
    assert y["Traction_ft"].max() > 100
    assert y["Axle_w"].max() > 1 and y["Axle_w"].min() < -1
    crown = y["Cable.node16_x"] - blocks["Bearing"]["parameters"]["offset_x"]
    assert y["Cable.node16_z"][0] == max(
        y[f"Cable.node{i}_z"][0] for i in range(cable["elements"] + 1))
    assert abs(crown[0]) < cable["length"] / (2 * cable["elements"])
    assert_allclose(crown[-1], crown[0], atol=.03)
    assert crown[np.searchsorted(t, 3.)] > .7
    assert y["Cable.node10_z"].max() > 5.

    # The idler is driven by contact alone. The wrap migrates to new nodes as
    # the rope travels. Neither sheave is kinematically tied to the car.
    assert y["Deflection_fn"].min() > 0
    assert y["Deflection_ft"].max() > 10
    assert y["Idler_w"].max() > 2 and y["Idler_w"].min() < -2
    pitch_radius = blocks["Deflector"]["parameters"]["lengthX"] / \
        2 + cable["radius"]
    assert_allclose(y["Idler_phi"][np.searchsorted(t, 3.)]
                    * pitch_radius, 1.3, atol=.05)
    assert abs(y["Idler_phi"][-1]) < .2
    assert y["Cable.node26_z"][0] - \
        y["Cable.node26_z"][np.searchsorted(t, 3.)] > 1.2
