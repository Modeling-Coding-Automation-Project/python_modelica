"""Saturation, measured magnetization and the two isolated windings."""

import numpy as np
import pytest
from numpy.testing import assert_allclose
from scipy.integrate import solve_ivp

from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit, series
from tests.support.models import load_model, solve


def results(tmp_path, data):
    model = load_model(tmp_path, data)
    yield solve(model, SimulationSettings(**data["settings"]))
    yield run(tmp_path / "project")


@pytest.mark.parametrize("voltage", [-12, 12])
def test_saturation_knee_and_parallel_conductance(tmp_path, voltage):
    data = series("NL1")
    data["blocks"][0]["parameters"]["V"] = voltage
    data["blocks"][-1]["parameters"]["Gp"] = 1e-4
    data["settings"].update(time_step=1e-6, end_time=2e-5)
    for result in results(tmp_path, data):
        y = result.variables
        flux = voltage * result.time / 10
        assert_allclose(y["NL1_flux"], flux, atol=1e-15)
        winding = 10 * (flux / .0002 + np.sign(flux) *
                        np.maximum(abs(flux) - 13e-6, 0) / .0002)
        assert_allclose(y["NL1_iMag"], winding, atol=1e-12)
        assert_allclose(y["NL1_i"], winding + 1e-4 * voltage)
        assert_allclose(y["V1_i"], -y["NL1_i"])


@pytest.mark.parametrize("mode", [1, 2])
def test_curve_symmetry_conversion_and_extrapolation(tmp_path, mode):
    data = series("NL1")
    data["settings"].update(time_step=1e-6, end_time=6e-5)
    coil = data["blocks"][-1]
    coil["initial"] = {"flux": -36e-6}
    # N=10 turns, 0.1 m path, 2e-5 m² section. Both tables describe the same core.
    coil["parameters"].update(coreMode=mode, currentTable=[0, 1, 4], fluxTable=[0, 12e-6, 24e-6],
                              fieldTable=[0, 100, 400], densityTable=[0, .6, 1.2],
                              coreLength=.1, coreArea=2e-5)
    for result in results(tmp_path, data):
        assert_allclose(result.variables["NL1_iMag"][::5],
                        [-7, -5.5, -4, -2.5, -1, -.5, 0, .5, 1, 2.5, 4, 5.5, 7], atol=1e-12)


def test_asymmetric_curve_preserves_negative_samples(tmp_path):
    data = series("NL1")
    data["settings"].update(time_step=1e-6, end_time=2e-5)
    coil = data["blocks"][-1]
    coil["initial"] = {"flux": -12e-6}
    coil["parameters"].update(
        coreMode=1, currentTable=[-3, 0, 1], fluxTable=[-12e-6, 0, 12e-6])
    for result in results(tmp_path, data):
        assert_allclose(
            result.variables["NL1_iMag"][::5], [-3, -1.5, 0, .5, 1], atol=1e-12)


@pytest.mark.parametrize("leakage", [0, .02])
def test_transformer_loaded_secondary(tmp_path, leakage):
    data = circuit("V1", "NTr1", "R1", "GND1", "GND2", wires=[
        ("V1.p", "NTr1.p1"), ("V1.n", "NTr1.n1"), ("V1.n", "GND1.p"),
        ("R1.p", "NTr1.p2"), ("R1.n", "NTr1.n2"), ("R1.n", "GND2.p")])
    data["settings"].update(time_step=1e-5, end_time=.003)
    transformer = data["blocks"][1]
    transformer["parameters"].update(N1=10, N2=20, R1=1, L1=.01, R2=.5, L2=leakage,
                                     Rm=20, L=.04, Lsat=.01, fluxSat=5e-5)
    data["blocks"][2]["parameters"]["R"] = 10
    if leakage:
        transformer["initial"] = {"i2": -.05}

    def rate(_, state):
        # Eliminate the secondary current when there is no secondary storage.
        flux, primary, *secondary = state
        mag = 250 * flux + 750 * max(flux - 5e-5, 0)
        emf = (20 * (primary + 2 * secondary[0] - mag) if leakage
               else (primary - mag) / (.05 + 4 / 10.5))
        derivatives = [emf / 10, (12 - primary - emf) / .01]
        if leakage:
            derivatives.append((-10.5 * secondary[0] - 2 * emf) / leakage)
        return derivatives

    reference = solve_ivp(rate, (0, .003), [0, 0, -.05] if leakage else [0, 0],
                          method="DOP853", rtol=1e-11, atol=1e-13, dense_output=True)
    for result in results(tmp_path, data):
        y = result.variables
        flux, primary, *secondary = reference.sol(result.time)
        assert flux[-1] > 5e-5
        assert_allclose(y["NTr1_flux"], flux, atol=1e-9)
        assert_allclose(y["NTr1_i1"], primary, atol=1e-6)
        if leakage:
            assert_allclose(y["NTr1_i2"], secondary[0], atol=1e-6)
        assert_allclose(y["NTr1_v2"], -10 * y["NTr1_i2"], atol=1e-12)
        assert_allclose(y["NTr1_v1"], 12)
        assert_allclose(y["V1_i"], -y["NTr1_i1"])


@pytest.mark.parametrize("parameters", [
    dict(coreMode=3), dict(N=0), dict(N=1.2), dict(Lsat=.0003), dict(L=0),
    dict(currentTable=[0, 1]), dict(fluxTable=[0]), dict(
        fieldTable=[0, 200, 200, 400, 600, 800]),
    dict(fieldTable=[0, 1], densityTable=[.1, .2]), dict(
        currentTable=[0, 1], fluxTable=[0, np.nan]),
    dict(currentTable=[0, 1], fluxTable=[0, 0]), dict(
        currentTable=[0, 1], fluxTable=[0, [1]]),
])
def test_invalid_core_parameters(parameters):
    data = series("NL1")
    data["blocks"][-1]["parameters"].update(parameters)
    with pytest.raises(ValueError):
        validate_diagram(data)
