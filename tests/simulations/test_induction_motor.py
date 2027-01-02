"""Induction motor equations checked against the per-phase T equivalent circuit."""

from copy import deepcopy
from math import pi

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations.settings import SimulationSettings
from src.python_modelica.simulations.solver import SympyPhiscalSolver
from tests.support.circuits import circuit
from tests.support.models import load_model, solve


@pytest.fixture(scope="module")
def balanced_motor(tmp_path_factory):
    wires = [("PhaseSplitter1.abc", "IM1.abc"),
             ("IM1.R", "Omega1.p"), ("Omega1.n", "RRef1.p")]
    for n, phase in enumerate("abc", 1):
        wires.extend(
            [(f"Vac{n}.p", f"PhaseSplitter1.{phase}"), (f"Vac{n}.n", "GND1.p")])
    data = circuit("IM1", "Omega1", "Vac1", "Vac2", "Vac3", "GND1", "PhaseSplitter1", "RRef1",
                   wires=wires)
    data["blocks"][0]["parameters"].update(
        N=2, Rs=1.2, Rr=0.9, Lls=0.004, Llr=0.006, Lm=0.08, B=0)
    for n, source in enumerate(data["blocks"][2:5]):
        source["parameters"].update(V=100, f=50, phase=pi / 2 - n * 2 * pi / 3)
    # The imposed speed changes between runs, but the symbolic network is identical.
    model = load_model(tmp_path_factory.mktemp("balanced_motor"), data)
    return model.generate(), model.parameters


@pytest.mark.parametrize("slip", [1.0, 0.06, 0.0, -0.06], ids=["locked", "motor", "synchronous", "generator"])
def test_balanced_supply_matches_steady_state_at_imposed_speed(balanced_motor, slip):
    equations, defaults = balanced_motor
    params = deepcopy(defaults)
    m = params.IM1
    omega = 2 * pi * params.Vac1.f
    synchronous_speed = omega / m.N
    params.Omega1.w0 = synchronous_speed * (1 - slip)

    # Peak phasors. Express the rotor branch as an admittance so it vanishes
    # at synchronous speed. Air-gap power divided by synchronous speed gives Te.
    z_stator = m.Rs + 1j * omega * m.Lls
    y_rotor = slip / (m.Rr + 1j * omega * m.Llr * slip)
    z_gap = 1 / (y_rotor + 1 / (1j * omega * m.Lm))
    current = params.Vac1.V / (z_stator + z_gap)
    gap_voltage = z_gap * current
    rotor_current = gap_voltage * y_rotor
    torque = 1.5 * (gap_voltage * rotor_current.conjugate()
                    ).real / synchronous_speed
    flux = m.Lm * (current - rotor_current) - m.Llr * rotor_current
    m.iAlpha, m.iBeta = current.real, current.imag
    m.psiAlpha, m.psiBeta = flux.real, flux.imag

    # Start on the periodic orbit and check that the time-domain equations
    # reproduce it for a full cycle, including the sign of regenerative torque.
    settings = SimulationSettings(time_step=5e-5, end_time=1 / params.Vac1.f)
    result = SympyPhiscalSolver().solve(equations, settings, params)
    y = result.variables
    rotation = np.exp(1j * omega * result.time)
    for n, phase in enumerate("abc"):
        expected = (current * rotation * np.exp(-1j * n * 2 * pi / 3)).real
        assert_allclose(y["IM1_i" + phase], expected, atol=1e-6)
        assert_allclose(y[f"Vac{n + 1}_i"], -expected, atol=1e-6)
    assert_allclose(y["IM1_psiAlpha"] + 1j * y["IM1_psiBeta"],
                    flux * rotation, atol=1e-8)
    assert_allclose(y["IM1_Te"], torque, atol=1e-6)
    assert_allclose(y["IM1_tau"], -torque, atol=1e-6)


def test_open_stator_residual_flux_rotates_and_decays(tmp_path):
    data = circuit("IM1")
    motor = data["blocks"][0]
    motor["parameters"].update(N=3, Rr=1.2, Lm=0.09, Llr=0.01, B=0, J=0.02)
    motor["initial"] = {"w": 20, "psiAlpha": 0.15, "psiBeta": -0.08}
    result = solve(load_model(tmp_path, data),
                   SimulationSettings(time_step=1e-4, end_time=0.1))
    y = result.variables
    # No stator current. Rotor flux rotates at N*w while rotor resistance
    # dissipates its stored energy. The stator sees the induced voltage.
    rate = -1.2 / 0.1 + 1j * 3 * 20
    flux = (0.15 - 0.08j) * np.exp(rate * result.time)
    assert_allclose(y["IM1_psiAlpha"] + 1j *
                    y["IM1_psiBeta"], flux, atol=1e-10)
    assert_allclose(y["IM1_vAlpha"] + 1j * y["IM1_vBeta"],
                    0.09 / 0.1 * rate * flux, atol=1e-9)
    for phase in "abc":
        assert_allclose(y["IM1_i" + phase], 0, atol=1e-12)
    assert_allclose(y["IM1_Te"], 0, atol=1e-12)
    assert_allclose(y["IM1_w"], 20)


def test_common_mode_voltage_excites_only_stator_leakage(tmp_path):
    data = circuit("IM1", "GroundedNeutral1", "V1", "GND1", wires=[
        ("IM1.abc", "GroundedNeutral1.abc"), ("IM1.n", "V1.n"), ("V1.p", "GND1.p"),
    ])
    data["blocks"][0]["parameters"].update(Rs=2, Lls=0.005)
    data["blocks"][2]["parameters"]["V"] = 6
    result = solve(load_model(tmp_path, data),
                   SimulationSettings(time_step=5e-5, end_time=0.01))
    y = result.variables
    current = 6 / 2 * (1 - np.exp(-2 * result.time / 0.005))
    assert_allclose(y["IM1_i0"], current)
    assert_allclose(y["V1_i"], -3 * current)
    for key in ("psiAlpha", "psiBeta", "Te", "w"):
        assert_allclose(y["IM1_" + key], 0, atol=1e-12)
