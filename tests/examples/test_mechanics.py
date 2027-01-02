"""Mechanical examples in the gallery and the guide."""

import json

import numpy as np
import pytest
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.simulations import runner
from src.python_modelica.simulations.settings import SimulationSettings
from src.python_modelica.simulations.solver import SympyPhiscalSolver
from tests import ROOT
from tests.support.models import load_model


TRANSLATION = ("M1_s", "M1_v", 7, 1)
ROTATION = ("J1_phi", "J1_w", np.sqrt(96), 2)


@pytest.mark.parametrize("path, responses", [
    ("documents/guides/mechanics.json", [TRANSLATION, ROTATION]),
    ("src/python_modelica/examples/mass_spring.json", [TRANSLATION]),
    ("src/python_modelica/examples/torsional_spring.json", [ROTATION]),
])
def test_damped_step_responses(tmp_path, path, responses):
    diagram = json.loads((ROOT / path).read_bytes())
    ProjectStore(tmp_path).create("", "motion", diagram)
    result = runner.run(tmp_path / "motion")
    t = result.time
    assert_allclose(t, np.linspace(0, 6, 6001))
    # Both rest at drive / stiffness = 0.1. Damped frequency and decay
    # follow from k / m = omega**2 + decay**2 and d / m = 2 * decay.
    for position, velocity, omega, decay in responses:
        transient = np.cos(omega * t) + decay / omega * np.sin(omega * t)
        expected = 0.1 * (1 - np.exp(-decay * t) * transient)
        speed = 0.1 * (omega**2 + decay**2) / omega * \
            np.exp(-decay * t) * np.sin(omega * t)
        assert_allclose(result.variables[position], expected, atol=1e-9)
        assert_allclose(result.variables[velocity], speed, atol=1e-9)


def test_motor_drives_body_in_mechanical_guide(tmp_path):
    diagram = json.loads(
        (ROOT / "documents/guides/dc-motor-interface.json").read_bytes())
    model = load_model(tmp_path, diagram)
    y = runner.run(tmp_path / "project").variables
    # About the joint axis the parallel axis theorem gives 0.034 + 0.6*(0.4² + 0.1²).
    assert_allclose(y["RInterface1_tau"], .136 /
                    (.136 + .02) * .2 * y["Motor1_i"])
    assert_allclose(y["RInterface1_tau"], -y["Motor1_tau"])
    assert_allclose(y["Motor1_w"], y["Body1_wz"])
    assert_allclose(y["Body1_wz"][-1], 7.16, atol=.005)
    # The coupled equations must also be complete without auxiliary outputs.
    dae, _ = model.generate()
    result = SympyPhiscalSolver().solve(
        dae, SimulationSettings(**diagram["settings"]), model.parameters)
    assert_allclose(result.variables["Body1_wz"], y["Motor1_w"])
