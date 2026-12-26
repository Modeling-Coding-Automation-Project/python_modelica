"""Electrical and thermal response of the cell outside the series pack."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.battery import properties
from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit, series
from tests.support.models import load_model, solve


@pytest.mark.parametrize("interval", [.4, 3.])
def test_cutoff_includes_final_tick_between_log_times(tmp_path, interval):
    data = series("I1", source="Cell1")
    data["blocks"][0]["parameters"].update(capacity=.01, socMin=.11)
    data["blocks"][0]["initial"] = {"soc": .2}
    data["blocks"][-1]["parameters"]["I"] = 3.6
    data["settings"].update(solver="rk45", time_step=.25, end_time=2, output_interval=interval)
    model = load_model(tmp_path, data)
    for result in (solve(model, SimulationSettings(**data["settings"])), run(tmp_path / "project")):
        t, y = result.time, result.variables
        assert_allclose(t, np.r_[np.arange(0, 1, interval), 1])
        assert_allclose(y["Cell1_soc"], .2 - .1*t)
        assert_allclose(y["Cell1_Q_flow"], 0)
        assert np.all(np.diff(y["Cell1_T"]) > 0)
        assert y["Cell1_vRC"][-1] < 0


def test_low_charge_does_not_stop_charging(tmp_path):
    data = series("I1", source="Cell1")
    data["blocks"][0]["initial"] = {"soc": 0}
    data["blocks"][-1]["parameters"]["I"] = -3.6
    data["settings"].update(time_step=.25, end_time=1)
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    assert result.time[-1] == 1
    assert_allclose(result.variables["Cell1_soc"], 3.6 * result.time / (3600 * 31))


def test_parallel_cells_share_load_by_internal_resistance(tmp_path):
    data = circuit("Cell1", "Cell2", "GND1", "R1", wires=[
        ("Cell1.n", "GND1.p"), ("Cell1.p", "Cell2.p"), ("Cell1.n", "Cell2.n"),
        ("Cell1.p", "R1.p"), ("Cell1.n", "R1.n"),
    ])
    data["blocks"][1]["initial"] = {"soc": .6}
    data["settings"].update(time_step=.25, end_time=1)
    model = load_model(tmp_path, data)
    for result in (solve(model, SimulationSettings(**data["settings"])), run(tmp_path / "project")):
        y = result.variables
        assert_allclose(y["Cell1_i"] + y["Cell2_i"] + y["R1_i"], 0, atol=1e-10)
        assert y["Cell1_i"][0] < 0 < y["Cell2_i"][0]
        for name in ("Cell1", "Cell2"):
            em, r0, *_ = properties(y[name+"_soc"], y[name+"_T"])
            assert_allclose(y["R1_v"], em + r0*y[name+"_i"] + y[name+"_vRC"])


def test_temperature_source_removes_cell_losses(tmp_path):
    data = circuit("Cell1", "GND1", "Tsrc1", "Tref1", "R1", wires=[
        ("Cell1.n", "GND1.p"), ("Cell1.p", "R1.p"), ("Cell1.n", "R1.n"),
        ("Cell1.heatPort", "Tsrc1.p"), ("Tsrc1.n", "Tref1.p"),
    ])
    data["blocks"][-1]["parameters"]["R"] = 1
    data["settings"].update(time_step=.25, end_time=1)
    load_model(tmp_path, data)
    y = run(tmp_path / "project").variables
    assert_allclose(y["Cell1_T"], 293.15)
    _, r0, r1, _ = properties(y["Cell1_soc"], y["Cell1_T"])
    losses = r0*y["Cell1_i"]**2 + y["Cell1_vRC"]**2/r1
    assert_allclose(y["Cell1_Q_flow"], -losses)
    assert_allclose(y["Tsrc1_Q_flow"], losses)
