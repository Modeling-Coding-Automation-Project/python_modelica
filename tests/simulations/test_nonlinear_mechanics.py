"""Signed spring and damper curves, with the same laws for translation and rotation."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.blocks.nonlinear_mechanics import make_lookup
from src.python_modelica.simulations.runner import run
from tests.simulations.test_mechanics import simulate
from tests.support.circuits import circuit
from tests.support.models import load_model


def prescribed(rotational):
    spring, damper, drive, ground, speed = (
        ("NLRSpring1", "NLRDamp1", "Omega1", "RRef1", "w0") if rotational else
        ("NLSpring1", "NLDamp1", "Vel1", "Ref1", "v0"))
    data = circuit(spring, damper, drive, ground, wires=[
        (spring + ".p", drive + ".p"), (spring + ".n", ground + ".p"),
        (damper + ".p", drive + ".p"), (damper + ".n", ground + ".p"),
        (drive + ".n", ground + ".p"),
    ])
    data["blocks"][2]["parameters"][speed] = -2
    data["settings"].update(end_time=.5, time_step=.01)
    return data


@pytest.mark.parametrize("rotational", [True, False])
@pytest.mark.parametrize("symmetry", [0, 1])
def test_polynomial_sign_preload_and_reaction(tmp_path, rotational, symmetry):
    data = prescribed(rotational)
    spring, damper, drive, _ = data["blocks"]
    spring["parameters"].update(preload=.5, coefficients=[1, 2, 3, 4, 5], symmetry=symmetry,
                                negativeCoefficients=[4, -1, 0, 0, 0.5])
    damper["parameters"].update(coefficients=[1, 2, 0, 0, 0], symmetry=symmetry,
                                negativeCoefficients=[0, 0, 3, 0, 0])
    time, variables = simulate(tmp_path, data)
    x = .5 - 2 * time
    load = x + 2 * x * abs(x) + 3 * x**3 + 4 * x**3 * abs(x) + 5 * x**5
    if symmetry:
        load = np.where(x < 0, 4 * x + x**2 + .5 * x**5, load)
    damping = -24 if symmetry else -10
    suffix = "_tau" if rotational else "_f"
    assert_allclose(variables[spring["name"] + suffix], load, atol=1e-12)
    assert_allclose(variables[damper["name"] + suffix], damping)
    assert_allclose(variables[drive["name"] + suffix], -load - damping)


@pytest.mark.parametrize("rotational", [True, False])
def test_lookup_on_both_elements_includes_origin_and_saturates(tmp_path, rotational):
    data = prescribed(rotational)
    spring, damper = data["blocks"][:2]
    spring["parameters"].update(parameterization=1, preload=.5, inputTable=[-.25, .25],
                                effortTable=[-2, 5], interpolation=0)
    damper["parameters"].update(parameterization=1, inputTable=[-1, 0, 1],
                                effortTable=[-4, 0, 2], extrapolation=1)
    time, variables = simulate(tmp_path, data)
    x = .5 - 2 * time
    suffix = "_tau" if rotational else "_f"
    assert_allclose(variables[spring["name"] + suffix],
                    np.where(x < 0, 8 * x, 20 * x), atol=1e-12)
    assert_allclose(variables[damper["name"] + suffix], -4)
    assert spring["parameters"]["inputTable"] == [-.25, .25]


def test_smooth_curve_with_linear_extrapolation_and_range_error(tmp_path):
    data = prescribed(False)
    spring = data["blocks"][0]
    # y=x² at 0, 1 and 2. Cubic Hermite slopes are 0, 1.5, 4.
    spring["parameters"].update(parameterization=1, inputTable=[
                                0, 1, 2], effortTable=[0, 1, 4])
    curve = make_lookup([("NLSpring1", spring["parameters"])])
    assert_allclose(curve(0, np.array(
        [-1., 0., .5, 1., 1.5, 2., 3.])), [0, 0, .3125, 1, 2.1875, 4, 8])
    spring["parameters"]["extrapolation"] = 2
    load_model(tmp_path, data)
    with pytest.raises(ValueError, match="NLSpring1"):
        run(tmp_path / "project")


@pytest.mark.parametrize("rotational", [False, True])
def test_unforced_mechanical_oscillator_dissipates_energy(tmp_path, rotational):
    mass, spring, damper, ref, pos, velocity = (
        ("J1", "NLRSpring1", "NLRDamp1", "RRef1", "phi", "w") if rotational else
        ("M1", "NLSpring1", "NLDamp1", "Ref1", "s", "v"))
    data = circuit(mass, spring, damper, ref, wires=[
        (mass + ".p", spring + ".p"), (mass + ".n", damper + ".p"),
        (spring + ".n", ref + ".p"), (damper + ".n", ref + ".p"),
    ])
    data["blocks"][0]["initial"] = {pos: .5}
    data["blocks"][1]["parameters"]["coefficients"] = [8, 0, 10, 0, 2]
    data["blocks"][2]["parameters"].update(parameterization=1, interpolation=1,
                                           inputTable=[-2, -.5, 0, 1, 2], effortTable=[-4, -.2, 0, .5, 3])
    data["settings"].update(end_time=2, time_step=.002, solver="rk4")
    _, variables = simulate(tmp_path, data)
    x, v = (variables[mass + "_" + field] for field in (pos, velocity))
    energy = .5 * v**2 + 4 * x**2 + 2.5 * x**4 + x**6 / 3
    assert min(x) < 0 and energy[-1] < .5 * energy[0]
    assert np.max(np.diff(energy)) < 1e-9


@pytest.mark.parametrize("changes", [
    dict(coefficients=[1, 2]), dict(negativeCoefficients=[0] * 5),
    dict(coefficients=[1, 1, 0, -1, 0]), dict(coefficients=[True, 1, 0, 0, 0]),
    dict(inputTable=[-1, 1], effortTable=[0, 1], interpolation=1),
    dict(inputTable=[-1, 0, 1], effortTable=[-2, 1, 2]),
    dict(inputTable=[-1, 1, 1], effortTable=[-2, 1, 2]),
    dict(effortTable=[0, 1]), dict(effortTable=[np.inf] * 8),
    dict(parameterization=2), dict(
        symmetry=-1), dict(interpolation=.5), dict(extrapolation=3),
])
def test_curve_input_validation(changes):
    data = circuit("NLSpring1")
    data["blocks"][0]["parameters"].update(changes)
    with pytest.raises(ValueError, match="NLSpring1"):
        validate_diagram(data)
