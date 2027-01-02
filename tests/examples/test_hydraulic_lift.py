"""End-to-end pump, fluid power, spool command and translational load."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.blocks.isothermal_liquid_properties import get_fluid
from src.python_modelica.simulations.runner import run
from tests import ROOT


def test_hydraulic_lift_raises_holds_and_lowers_one_tonne(tmp_path):
    diagram = json.loads(
        (ROOT / "src/python_modelica/examples/hydraulic_lift.json").read_bytes())
    oil = diagram["settings"]["isothermal_liquid"]
    assert oil["fluid"] == "HydraulicOil"
    bulk = get_fluid(oil).bulk_modulus(0)
    parts = {b["name"]: b["parameters"] for b in diagram["blocks"]}
    for name, target in [("Supply", 1.5e9), ("HoseA", 50e6), ("HoseB", 50e6), ("Cylinder", 200e6)]:
        assert_allclose(1 / (1 / bulk + parts[name]["wallCompliance"]), target)
    ProjectStore(tmp_path).create("", "lift", diagram)
    result = run(tmp_path / "lift")
    time, v = result.time, result.variables
    assert_allclose(time[[0, -1]], [0, 20])
    assert_allclose(v["Pump_w"], 60 * np.pi)
    assert_allclose(v["Valve_control"], np.select(
        [(time >= .5) & (time < 6), (time >= 8.5) & (time < 16)], [1, -1]))
    assert_allclose(v["Orifice_opening"], np.where(
        v["Valve_control"] < 0, 0, 1))
    assert_allclose(v["Cylinder_s"], v["Load_s"])
    assert_allclose(v["Cylinder_f"][0], -9810)
    assert_allclose(v["Cylinder_pB"], v["Balance_pLS"])
    assert_allclose(v["Cylinder_qA"] + v["CheckA_qB"] +
                    v["Balance_qA"], 0, atol=1e-15)
    assert_allclose(v["Cylinder_qB"] + v["CheckB_qB"] +
                    v["Orifice_qB"], 0, atol=1e-15)
    assert_allclose(v["Pump_qA"] + v["Supply_qA"] +
                    v["Relief_qA"] + v["Valve_qP"], 0, atol=1e-15)
    assert 18e6 < v["Supply_pA"].max() < 19e6
    for port in ("Cylinder_pA", "Cylinder_pB", "HoseA_pA", "HoseB_pA"):
        # Absolute pressure must remain positive.
        assert v[port].min() > -101325, port

    up = (time >= 1) & (time < 6)
    hold = (time >= 7) & (time < 8.5)
    down = (time >= 9) & (time < 15)
    assert np.all(v["Load_v"][up] > 0)
    assert np.all(v["Orifice_qB"][up] > 0)
    assert_allclose(v["CheckB_qA"][up], 0)
    assert_allclose(v["Load_s"][hold], .8, atol=.06)
    assert np.ptp(v["Load_s"][hold]) < 1e-4
    assert np.all(v["Load_v"][down] < 0)
    assert_allclose(v["Orifice_qB"][down], 0)
    assert np.all(v["CheckB_qA"][down] > 0)
    assert np.all(v["Balance_qA"][down] > 0)
    assert_allclose(v["Load_s"][time >= 16], 0, atol=5e-5)
    assert_allclose(v["Load_v"][-1], 0, atol=1e-6)
