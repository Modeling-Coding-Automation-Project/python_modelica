"""Refresh only the live outputs affected by a controller write."""

from unittest.mock import patch

from numpy.testing import assert_allclose

from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import contact
from src.python_modelica.simulations.cpp import MatrixProgram
from src.python_modelica.simulations.runner import _load_simulator, record
from tests.support.circuits import circuit, series


def _simulator(tmp_path, data):
    data["settings"].update(simulation_mode="cpp", solver="euler",
                            time_step=.001, end_time=.002, gravity=0.)
    ProjectStore(tmp_path).create("", "model", data)
    # Exercise the generated dependency information and the real controller.
    # These sample evaluations do not require a native integration kernel.
    with patch.object(MatrixProgram, "compile"):
        return _load_simulator(tmp_path / "model")


def test_rate_only_change_skips_refresh_but_voltage_alias_updates_immediately(tmp_path):
    data = series("L1")
    data["blocks"][0]["controller"] = {"write": ["v"]}
    data["blocks"][-1]["controller"] = {"write": ["L"]}
    data["controller_code"] = """
        L1_L = 1 + round(time / .001)
        V1_v = 12 if time < .002 else 6
    """
    sim = _simulator(tmp_path, data)
    with patch.object(sim, "_update_outputs", wraps=sim._update_outputs) as update:
        assert sim.step()
        update.assert_called_once()
        assert_allclose([sim.L1_L, sim.L1_i, sim.L1_v], [2, .012, 12])
        update.reset_mock()
        assert sim.step()
        assert update.call_count == 2
        assert_allclose([sim.L1_L, sim.L1_i, sim.L1_v,
                        sim.V1_V], [3, .018, 6, 6])


def test_only_changes_affecting_the_interface_repeat_the_spatial_solve(tmp_path):
    data = circuit("TInterface1", "F1", "Body1", "Fixed1", "Ref1", "MBS1", "V1", "R1", "GND1", wires=[
        ("F1.p", "TInterface1.p"), ("F1.n", "Ref1.p"), ("Ref1.p", "TInterface1.n"),
        ("Fixed1.frame_b", "TInterface1.frame_a"), ("TInterface1.frame_b", "MBS1.p"),
        ("MBS1.n", "Body1.frame_a"), ("MBS1.ref", "Fixed1.frame_b"),
        ("V1.p", "R1.p"), ("R1.n", "V1.n"), ("V1.n", "GND1.p"),
    ])
    data["blocks"][1]["controller"] = {"write": ["F"]}
    data["blocks"][6]["controller"] = {"read": ["V"], "write": ["v"]}
    data["controller_code"] = """
        F1_F = 5 if V1_V <= 6 else 2
        V1_v = max(6, V1_V - 3)
    """
    sim = _simulator(tmp_path, data)
    assert_allclose([sim.MBS1_fx, sim.R1_i], [2, .09])
    # Hold the state fixed. The first command changes only the unrelated
    # circuit. The next changes the force measured at the same position.
    with patch.object(sim._coupling, "sample", wraps=sim._coupling.sample) as solve, \
            patch.object(sim._mechanism, "observations", wraps=sim._mechanism.observations) as observe:
        sim._sample()
        solve.assert_called_once()
        observe.assert_called_once()
        assert_allclose([sim.MBS1_fx, sim.R1_i], [2, .06])
        solve.reset_mock()
        observe.reset_mock()
        sim._sample()
        assert solve.call_count == observe.call_count == 2
        assert_allclose(
            [sim.MBS1_fx, sim.TInterface1_f, sim.R1_i], [5, 5, .06])


def test_new_drive_effort_reuses_section_loads_and_contact_points_at_the_same_state(tmp_path):
    data = circuit("TInterface1", "F1", "FlexibleBeam1", "Fixed1", "Ref1", "MBS1",
                   "ContactForce1", "Fixed2", wires=[
                       ("F1.p", "TInterface1.p"), ("F1.n",
                                                   "Ref1.p"), ("Ref1.p", "TInterface1.n"),
                       ("Fixed1.frame_b",
                        "TInterface1.frame_a"), ("TInterface1.frame_b", "MBS1.p"),
                       ("MBS1.n", "FlexibleBeam1.frame_a"), ("MBS1.ref",
                                                             "Fixed1.frame_b"),
                       ("FlexibleBeam1.frame_b", "ContactForce1.frame_a"), (
                           "ContactForce1.frame_b", "Fixed2.frame_b"),
                   ])
    data["blocks"][0]["controller"] = {"read": ["f"]}
    data["blocks"][1]["controller"] = {"write": ["F"]}
    data["controller_code"] = "F1_F = 5 + TInterface1_f"
    sim = _simulator(tmp_path, data)
    before = sim.TInterface1_f
    beam, = sim._mechanism.beams
    with patch.object(beam, "evaluate", wraps=beam.evaluate) as sections, \
            patch.object(contact, "_evaluate_contacts", wraps=contact._evaluate_contacts) as points, \
            patch.object(sim._coupling, "_solve", wraps=sim._coupling._solve) as solve:
        sim._sample()
        # The new effort changes the reactions at the same spatial state.
        assert solve.call_count == 2
        assert sections.call_count == points.call_count == 1
    assert sim.ContactForce1_fn > 0.
    assert_allclose([sim.TInterface1_f, sim.MBS1_fx], before + 5.)


def test_world_force_updates_probe_without_a_scalar_interface(tmp_path):
    data = circuit("MBS1", "WorldForce1", "Body1", wires=[
        ("WorldForce1.frame_b", "MBS1.p"), ("MBS1.n", "Body1.frame_a"),
    ])
    sensor, force, body = data["blocks"]
    sensor["controller"] = {"read": ["distance"]}
    force["controller"] = {"write": ["fx"]}
    body["parameters"].update(m=1, r_CM_x=0, r_CM_y=0, r_CM_z=0)
    body["initial"] = dict(vx=1)
    data["controller_code"] = "WorldForce1_fx = 2 + MBS1_distance"
    y = record(_simulator(tmp_path, data)).variables
    assert_allclose(y["MBS1_fx"], 2 + y["Body1_x"])
    assert_allclose(y["MBS1_power"], y["WorldForce1_fx"] * y["Body1_vx"])


def test_power_window_replaces_the_current_sample_after_a_write(tmp_path):
    data = circuit("Vac3ph1", "TPS1", "YLoad1", wires=[
        ("Vac3ph1.abc", "TPS1.p"), ("TPS1.n", "YLoad1.abc"),
    ])
    source, sensor, load = data["blocks"]
    source["parameters"]["V"] = 10
    source["controller"] = {"write": ["V"]}
    sensor["parameters"]["movingAverageTime"] = .003
    sensor["controller"] = {"read": ["activePower"]}
    load["parameters"]["R"] = 10
    data["controller_code"] = """
        tick = round(time / .001)
        assert abs(TPS1_activePower - (10, 40, 220/3)[tick]) < 1e-9
        Vac3ph1_V = 20 + 10 * tick
    """
    y = record(_simulator(tmp_path, data)).variables
    assert_allclose(y["TPS1_activePower"], [40, 65, 290 / 3])


def test_shared_expressions_are_available_on_both_passes(tmp_path):
    data = circuit("V1", "GND1", "R1", "R2", "V2", "R3", wires=[
        ("V1.n", "GND1.p"), ("V1.p", "R1.p"), ("R1.n", "R2.p"), ("R2.n", "V1.n"),
        ("V2.n", "GND1.p"), ("V2.p", "R3.p"), ("R3.n", "V2.n"),
    ])
    data["blocks"][0]["controller"] = {"write": ["v"]}
    data["controller_code"] = "V1_v = 6 + 1000 * time"
    sim = _simulator(tmp_path, data)
    # Sequential writes to the source change both drops and the common current.
    for step in range(3):
        if step:
            sim.step()
        expected = (6 + step) / (sim.R1_R + sim.R2_R)
        assert_allclose([sim.R1_i, sim.R2_i, sim.R1_v, sim.R2_v],
                        [expected, expected, expected * sim.R1_R, expected * sim.R2_R])
    # An independent branch is evaluated only on the first pass at each tick.
    sim.R3_i = -1.
    sim._update_outputs(repeat=True)
    assert sim.R3_i == -1.
    sim._update_outputs()
    assert_allclose(sim.R3_i, .12)


def test_switch_network_coefficients_are_live_output_dependencies():
    from types import SimpleNamespace

    import sympy as sp

    from src.python_modelica.simulations.solver import _NETWORK, _control_dependencies

    left, right = sp.symbols("Switch_control Source_V")
    controller = SimpleNamespace(
        targets=(("Switch", "Switch", "control"), ("Source", "Source", "V")))
    network = ((1 + left,), (right,))
    spatial, scalar = _control_dependencies(
        controller, (), [_NETWORK], network)
    assert spatial == ()
    assert set(scalar) == {"Switch_control", "Source_V"}
