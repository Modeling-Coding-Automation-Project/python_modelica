"""Axle and hub signs, limits and energy balance of the longitudinal tire."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.blocks.tire import longitudinal_slip
from src.python_modelica.simulations.runner import run
from tests.simulations.test_mechanics import simulate
from tests.support.circuits import circuit
from tests.support.models import load_model


def rolling(v, w, **params):
    diagram = circuit("Tire1", "Omega1", "RRef1", "Vel1", "Ref1", wires=[
        ("Tire1.A", "Omega1.p"), ("Omega1.n", "RRef1.p"),
        ("Tire1.H", "Vel1.p"), ("Vel1.n", "Ref1.p"),
    ])
    diagram["blocks"][0]["parameters"].update(params)
    diagram["blocks"][1]["parameters"]["w0"] = w
    diagram["blocks"][3]["parameters"]["v0"] = v
    diagram["settings"]["end_time"] = .01
    return diagram


@pytest.mark.parametrize("v,w,slip", [
    (0, 0, 0), (9, 30, 0), (10, 0, -1), (10, 40, .2), (-10, -40, -.2),
    (0, 1, .3), (.5, -10, -1.5), (2, 100, 1.5),
])
def test_traction_and_axle_reaction(tmp_path, v, w, slip):
    _, x = simulate(tmp_path, rolling(v, w, rollingResistance=.015))
    b = 10 * slip
    fx = 3000 * np.sin(1.9 * np.arctan(b - .97 * (b - np.arctan(b))))
    torque = .3 * fx + .015 * .3 * 3000 * np.tanh(.3 * w)
    assert_allclose(x["Tire1_slip"], slip, atol=1e-15)
    assert_allclose(x["Tire1_fx"], fx, atol=1e-10)
    assert_allclose(x["Tire1_tauA"], torque, atol=1e-10)
    assert_allclose(x["Tire1_fH"], -fx, atol=1e-10)
    assert_allclose(x["Tire1_lossPower"], w * torque - v * fx, atol=1e-10)
    assert np.all(x["Tire1_lossPower"] >= -1e-10)


def test_driving_torque_accelerates_both_masses(tmp_path):
    data = circuit("Tire1", "Torque1", "M1", "RRef1", wires=[
        ("Torque1.p", "Tire1.A"), ("Torque1.n", "RRef1.p"), ("Tire1.H", "M1.p"),
    ])
    tire, source, body, _ = data["blocks"]
    tire["parameters"].update(J=2, initialSpeed=10)
    source["parameters"]["tau0"] = 150
    body["parameters"]["m"] = 350
    body["initial"] = dict(v=3)
    data["settings"].update(time_step=.0002, end_time=.1)
    t, x = simulate(tmp_path, data)
    assert x["Tire1_wA"][0] == 10 and x["Tire1_wA"][-1] > 10
    assert x["Tire1_vH"][0] == 3 and x["Tire1_vH"][-1] > 3
    assert_allclose(x["Tire1_vH"], x["M1_v"])
    assert_allclose(x["Tire1_tauA"], 150)
    # Eliminate the time-varying contact force between the two balances.
    momentum = 2 * (x["Tire1_wA"] - 10) + .3 * 350 * (x["M1_v"] - 3)
    assert_allclose(momentum, 150 * t, atol=1e-11)


def test_live_normal_load_and_road_condition(tmp_path):
    data = rolling(10, 40, J=0)
    data["blocks"][0]["controller"] = {
        "read": ["slip", "fx"], "write": ["normalLoad", "D"]}
    data["controller_code"] = ("Tire1_normalLoad = 3000 if time < .006 else 0\n"
                               "Tire1_D = 1 if time < .003 else .5")
    load_model(tmp_path, data)
    x = run(tmp_path / "project").variables
    fx = x["Tire1_fx"]
    assert 0 < fx[0] <= 3000
    assert_allclose(fx[3:6], fx[0] / 2)
    assert_allclose(fx[6:], 0)
    assert_allclose(x["Tire1_tauA"], .3 * fx)


@pytest.mark.parametrize("params", [
    dict(radius=0), dict(normalLoad=-
                         1), dict(B=0), dict(C=0), dict(D=-1), dict(vLow=0),
    dict(slipMin=0), dict(slipMax=-1), dict(rollingResistance=-.001), dict(J=-1),
])
def test_invalid_tire_parameters(params):
    with pytest.raises(ValueError, match="Tire1"):
        validate_diagram(rolling(0, 0, **params))


def test_slip_transitions_are_bounded_and_differentiable():
    def locked(v):
        return longitudinal_slip(v, 0., 1., -1.5, 1.5)

    def spinning(speed):
        return longitudinal_slip(0., speed, 1., -1.5, 1.5)

    h = 1e-7
    for f, limit in [(locked, 1.), (spinning, 1.5)]:
        for v in (-limit - .05, -limit + .05, 0., limit - .05, limit + .05):
            assert (f(v) - f(v - h)) / \
                h == pytest.approx((f(v + h) - f(v)) / h, abs=1e-5)
    assert longitudinal_slip(0, 100, 1, -1, .1) == .1
    assert longitudinal_slip(0, -100, 1, -.2, 1) == -.2
