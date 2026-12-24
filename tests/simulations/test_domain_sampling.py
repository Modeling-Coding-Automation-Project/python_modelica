"""Base clocks, partial intervals and sampled 1D/3D coupling."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.simulations import runner
from src.python_modelica.simulations.settings import SimulationSettings, domain_strides
from tests.simulations.test_multibody_interfaces import simulate
from tests.simulations.test_sampled_interfaces import torque_drive
from tests.support.circuits import circuit, series
from tests.support.models import load_model


@pytest.mark.parametrize("periods", [
    None, [], 1, {"unknown": .002}, {"thermal": True}, {"electrical": 0},
    {"threePhase": -.001}, {"thermal": .0005}, {"rotational": .0015},
    {"translational": np.nan}, {"multibody": np.inf}, {"multibody": "0.002"},
])
def test_invalid_domain_steps(periods):
    data = circuit()
    data["settings"]["domain_time_steps"] = periods
    with pytest.raises(ValueError):
        validate_diagram(data)


def test_domain_periods_use_exact_decimal_ratios():
    assert domain_strides(SimulationSettings()) == {}
    assert domain_strides(SimulationSettings(time_step=.0001, domain_time_steps={
        "electrical": .0001, "thermal": .0003, "multibody": .002,
    })) == {"electrical": 1, "thermal": 3, "multibody": 20}
    with pytest.raises(ValueError):
        SimulationSettings(time_step=.0001, domain_time_steps={"thermal": .00030000000000001})


@pytest.mark.parametrize("method", ["rk4", "rk45", "radau"])
def test_decoupled_domains_have_independent_clocks_and_partial_last_step(tmp_path, method):
    data = series("R1", "C1")
    data["blocks"].extend(circuit("Body1")["blocks"])
    data["settings"].update(solver=method, time_step=.001, end_time=.0075, gravity=10,
                            domain_time_steps={"electrical": .003, "multibody": .004})
    t, y = simulate(tmp_path, data)
    assert_allclose(t, np.r_[np.arange(8)*.001, .0075])
    electrical = np.array([0, 0, 0, 3, 3, 3, 6, 6, 7.5]) * .001
    spatial = np.array([0, 0, 0, 0, 4, 4, 4, 4, 7.5]) * .001
    assert_allclose(y["C1_v"], -12*np.expm1(-electrical/.01), atol=.0005)
    assert_allclose(y["Body1_z"], -5 * spatial**2, atol=1e-13)
    assert_allclose(y["Body1_vz"], -10 * spatial, atol=1e-13)


@pytest.mark.parametrize("steps", [0, 1])
def test_direct_coupling_uses_base_clock_and_delayed_drive_keeps_every_impulse(tmp_path, steps):
    data = torque_drive()
    data["settings"].update(time_step=.01, end_time=.095, gravity=0,
                            domain_time_steps={"multibody": .04})
    source, port, body = data["blocks"][:3]
    source["controller"] = {"write": ["tau0"]}
    port["parameters"]["delaySteps"] = steps
    body["parameters"].update(I_33=1, r_CM_x=0, r_CM_y=0)
    data["controller_code"] = "Torque1_tau0 = 1 + 100*time"
    load_model(tmp_path, data)
    sim = runner._load_simulator(tmp_path / "project")
    assert sim.motion_stride == (4 if steps else 1)
    y = runner.record(sim).variables
    if steps:
        # Torque [0,1,2,3] then [4,5,6,7] then 8 for 10 ms and 9 for 5 ms.
        assert_allclose(y["Body1_wz"], [0]*4 + [.06]*4 + [.28]*2 + [.405])
    else:
        assert_allclose(np.diff(y["Body1_wz"]), np.r_[np.arange(1, 10)*.01, .05])
    assert_allclose(y["Torque1_tau0"], np.r_[np.arange(1, 11), 10])


def test_prescribed_speed_integrates_delayed_filtered_input_and_logging_is_passive(tmp_path):
    data = circuit("Vel1", "TInterface1", "Ref1", "Body1", wires=[
        ("Vel1.p", "TInterface1.p"), ("Vel1.n", "TInterface1.n"),
        ("Ref1.p", "TInterface1.n"), ("TInterface1.frame_b", "Body1.frame_a"),
    ])
    data["settings"].update(time_step=.01, end_time=.095, gravity=0, solver="rk45",
                            domain_time_steps={"multibody": .04})
    data["blocks"][0]["parameters"]["v0"] = 1.5
    data["blocks"][1]["parameters"].update(delaySteps=1, timeConstant=.02)
    t, y = simulate(tmp_path, data)
    elapsed = np.maximum(np.r_[np.zeros(4), np.full(4, .04), .08, .08, .095] - .01, 0)
    speed = -1.5*np.expm1(-elapsed/.02)
    assert_allclose(y["Body1_vx"], speed, atol=1e-12)
    assert_allclose(y["Body1_x"], 1.5*elapsed - .02*speed, atol=1e-12)
    sim = runner._load_simulator(tmp_path / "project")
    sim.output_interval = .0025
    result = runner.record(sim)
    for key, values in y.items():
        assert_allclose(result.variables[key][np.rint(t/.0025).astype(int)], values)


def test_fast_controller_writes_do_not_change_the_start_of_a_slow_step(tmp_path):
    data = series("R1", "C1")
    data["settings"].update(time_step=.001, end_time=.007, solver="euler",
                            domain_time_steps={"electrical": .003})
    data["blocks"][0]["controller"] = {"write": ["V"]}
    data["controller_code"] = "V1_V = 1 + 1000*time"
    load_model(tmp_path, data)
    y = runner.run(tmp_path / "project").variables
    # RC = 10 ms. The three Euler steps use 1, 4 and 7 V respectively.
    assert_allclose(y["V1_V"], np.arange(1, 9))
    assert_allclose(y["V1_v"], [1, 1, 1, 4, 4, 4, 7, 8])
    assert_allclose(y["C1_v"], [0, 0, 0, .3, .3, .3, 1.41, 1.969])
