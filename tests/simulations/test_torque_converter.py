"""Torque converter shaft reactions and energy balance in both solver paths."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations.runner import run
from tests.simulations.test_mechanics import simulate
from tests.support.circuits import circuit
from tests.support.models import load_model


def prescribed(impeller, turbine):
    data = circuit("Converter1", "Omega1", "Omega2", "RRef1", wires=[
        ("Converter1.p", "Omega1.p"), ("Converter1.n", "Omega2.p"),
        ("Omega1.n", "RRef1.p"), ("Omega2.n", "RRef1.p"),
    ])
    data["blocks"][1]["parameters"]["w0"] = impeller
    data["blocks"][2]["parameters"]["w0"] = turbine
    data["settings"]["end_time"] = .02
    return data


@pytest.mark.parametrize("rpm_i,rpm_t,ratio,ti", [
    (1000, 500, 1.5462, 66.322), (500, 1000,
                                  1., -46.43), (-1000, -500, 1.5462, -66.322),
])
def test_prescribed_speeds_report_inward_torque_at_each_shaft(tmp_path, rpm_i, rpm_t, ratio, ti):
    wi, wt = rpm_i * np.pi / 30, rpm_t * np.pi / 30
    t, x = simulate(tmp_path, prescribed(wi, wt))
    assert_allclose(x["Converter1_wI"], wi)
    assert_allclose(x["Converter1_wT"], wt)
    assert_allclose(x["Converter1_w"], wi - wt)
    assert_allclose(x["Converter1_phi"], (wi - wt) * t)
    assert_allclose(x["Converter1_speedRatio"], .5)
    assert_allclose(x["Converter1_torqueRatio"], ratio)
    assert_allclose(x["Converter1_tau"], ti)
    assert_allclose(x["Converter1_tauT"], -ratio * ti)
    assert_allclose(x["Omega1_tau"], -ti)
    assert_allclose(x["Omega2_tau"], ratio * ti)
    assert_allclose(x["Converter1_lossPower"], ti * (wi - ratio * wt))


@pytest.mark.parametrize("wi,wt", [(180, 45), (45, 180)])
def test_two_inertias_lose_energy_at_the_rate_absorbed_by_the_converter(tmp_path, wi, wt):
    data = circuit("Converter1", "J1", "J2", wires=[
                   ("Converter1.p", "J1.p"), ("Converter1.n", "J2.p")])
    _, impeller, turbine = data["blocks"]
    impeller.update(parameters={"J": .8}, initial={"w": wi})
    turbine.update(parameters={"J": .4}, initial={"w": wt})
    data["settings"].update(time_step=.0001, end_time=.2)
    t, x = simulate(tmp_path, data)
    impeller_speed, turbine_speed = x["J1_w"], x["J2_w"]
    assert_allclose(x["Converter1_wI"], impeller_speed)
    assert_allclose(x["Converter1_wT"], turbine_speed)
    assert_allclose(x["Converter1_tau"], -x["J1_tau"])
    assert_allclose(x["Converter1_tauT"], -x["J2_tau"])
    assert np.all(np.diff(np.abs(impeller_speed - turbine_speed)) < 0)
    loss = x["Converter1_lossPower"]
    assert np.all(loss >= 0)
    energy = .5 * (.8 * impeller_speed**2 + .4 * turbine_speed**2)
    assert_allclose(np.trapezoid(loss, t), energy[0] - energy[-1], rtol=2e-6)


def test_turbine_overtakes_impeller_and_drives_it_in_coast_mode(tmp_path):
    data = circuit("Converter1", "J1", "J2", "Torque1", "RRef1", wires=[
        ("Converter1.p", "J1.p"), ("Converter1.n", "J2.p"),
        ("J2.n", "Torque1.p"), ("Torque1.n", "RRef1.p"),
    ])
    data["blocks"][1]["initial"] = {"w": 100}
    data["blocks"][2]["initial"] = {"w": 98}
    data["blocks"][3]["parameters"]["tau0"] = 200
    data["settings"].update(end_time=.03, solver="rk45", output_interval=.0005)
    _, x = simulate(tmp_path, data)
    slip = x["Converter1_w"]
    assert slip[0] > 0 > slip[-1]
    assert np.all(np.sign(slip) == np.sign(x["Converter1_tau"]))
    assert np.all(x["Converter1_lossPower"] >= 0)


def test_controller_scales_custom_capacity_independently_of_a_parallel_converter(tmp_path):
    data = prescribed(1000 * np.pi / 30, 500 * np.pi / 30)
    data["blocks"][0]["parameters"].update(
        speedRatioTable=[0, 1], torqueRatioTable=[2, 1],
        driveCapacityTable=[.0002, 0], coastCapacityTable=[.0001, 0])
    data["blocks"][0]["controller"] = {"write": ["capacityScale"]}
    data["controller_code"] = "Converter1_capacityScale = 0 if time < .01 else .5"
    data["blocks"].extend(circuit("Converter2")["blocks"])
    for pin in ("p", "n"):
        data["connections"].append({"id": "link" + pin, "from": {"block": "Converter1", "pin": pin},
                                    "to": {"block": "Converter2", "pin": pin}})
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    x = result.variables
    torque = np.where(result.time < .01, 0, 50)
    assert_allclose(x["Converter1_tau"], torque)
    assert_allclose(x["Converter1_tauT"], -1.5 * torque)
    assert_allclose(x["Converter2_tau"], 66.322)
    assert_allclose(x["Omega1_tau"], -torque - 66.322)
