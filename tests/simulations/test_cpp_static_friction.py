"""Native friction solves with varying contact counts and redundant constraints."""

from types import SimpleNamespace
from unittest.mock import Mock
import shutil

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations import static_friction
from src.python_modelica.simulations.cpp import MatrixProgram
from tests.simulations.test_static_friction import box_on_floor


@pytest.fixture(scope="module")
def build_dir(tmp_path_factory):
    pytest.importorskip("pybind11")
    if not shutil.which("cmake"):
        pytest.skip("CMake is required to compile the C++ kernels")
    return tmp_path_factory.mktemp("sticking")


@pytest.fixture(scope="module")
def native(build_dir):
    program = MatrixProgram(build_dir, [], {}, {})
    program.compile(box_on_floor(), None)
    return program.module


def test_fixed_step_grows_only_when_sticking_points_exceed_capacity(build_dir):
    model = box_on_floor(load=(1.2, -1.6))
    # Split the same floor stiffness among 17 overlapping pairs. All four
    # corners per pair must survive collection for the box to stay at rest.
    block, = model.contacts
    block.pairs *= 17
    block.parameters["k"] /= 17
    MatrixProgram(build_dir, [], {}, {}).compile(model, None)
    plan = model._fixed_step
    initial = model.state.y.copy()
    assert (plan.capacity, plan.growths) == (64, 0)
    for step in range(2):
        model.state.y[2] = .01  # clear the active set, retain the work buffers
        model.step(.001, "euler", {})
        assert model.state.y[model.state.split + 2] < 0.
        assert (plan.capacity, plan.growths) == (
            (64, 0) if not step else (128, 1))
        model.state.y[:] = initial
        model.step(.001, "rk4", {})
        assert_allclose(model.state.y, initial, atol=1.e-10)
        assert (plan.capacity, plan.growths) == (128, 1)
    assert (plan.steps, plan.stages, plan.fallbacks) == (4, 10, 0)


@pytest.mark.parametrize("load,spin,columns", [
    ((1.2, -1.6), 0., 9),  # four sticking corners, two tangents each
    ((8., -6.), 0., 9),    # simultaneous saturation
    ((1.2, -1.6), .002, 3),  # one sticking corner, three sliding
])
@pytest.mark.parametrize("reverse", [False, True])
def test_sticking_uses_one_native_motion_solve(native, monkeypatch, load, spin, columns, reverse):
    model = box_on_floor(load=load, spin=spin, reverse=reverse)
    reference = model.sample()
    module = SimpleNamespace(**vars(native))
    model.bind_cpp(module)
    solve = Mock(wraps=module.motion_6)
    module.motion_6 = solve
    unexpected = Mock(side_effect=AssertionError("Python friction path"))
    monkeypatch.setattr(np.linalg, "solve", unexpected)
    monkeypatch.setattr(np.linalg, "lstsq", unexpected)
    monkeypatch.setattr(static_friction.NativeFriction, "add", unexpected)
    monkeypatch.setattr(static_friction, "_reactions", unexpected)
    actual = model.sample()
    solve.assert_called_once()
    assert solve.call_args.args[1].shape == (6, columns)
    assert actual.keys() == reference.keys()
    for name in reference:
        assert_allclose(actual[name], reference[name],
                        atol=1.e-10, err_msg=name)


@pytest.mark.parametrize("case,count", [
    ("prescribed", 1), ("cutoff", 2), ("redundant",
                                       4), ("saturated", 7), ("nonsymmetric", 3),
])
def test_variable_svd_and_constraint_reactions(native, case, count):
    # Use independent X/Y rows so the response of the top block equals
    # the requested mobility. Two extra unknowns represent actuator loads.
    n = 2 * count
    rng = np.random.default_rng(190)
    basis = rng.normal(size=(n, max(1, n - 3)))
    mobility = basis @ basis.T
    limits = rng.uniform(.3, 2., count)
    demand = rng.normal(size=n)
    if case == "prescribed":
        mobility.fill(0.)
    elif case == "cutoff":
        limits.fill(1.)
        mobility = np.diag([1., .001, .9e-9, 1.1e-9])
        demand = np.array([.1, 0., 2.e-10, 2.e-10])
    elif case == "saturated":
        demand *= 100
    elif case == "nonsymmetric":
        mobility += np.eye(n) + rng.normal(size=(n, n)) * .03

    collector = native.Sticking(n, .001, True)
    assert not collector.active
    for i, limit in enumerate(limits):
        rows = np.zeros((3, n))
        rows[:2, 2 * i:2 * i + 2] = np.eye(2)
        collector.add_surface(i, 0, -1., [i, 0., 0.], [0., 0., 1.], limit, np.zeros(3),
                              [*demand[2 * i:2 * i + 2], 0.], rows)
    assert collector.active
    rhs = rng.normal(size=n + 2)
    loads = collector.loads(rhs)
    assert_allclose(loads[:, 0], rhs)
    assert_allclose(loads[:, 1:], np.eye(n + 2, n))
    response = rng.normal(size=loads.shape)
    response[:n, 0] = 0.
    response[:n, 1:] = mobility
    force = static_friction._reactions(mobility, demand, limits)
    calls = []
    actual, totals = collector.resolve(
        response, True, lambda *args: calls.append(args))
    assert_allclose(actual, response[:, 0] +
                    response[:, 1:] @ force, atol=1e-10)
    assert len(calls) == count
    for i, (block, pair, point, world) in enumerate(calls):
        assert (block, pair, point) == (i, 0, [i, 0., 0.])
        assert_allclose(
            world, [-force[2 * i], -force[2 * i + 1], 0.], atol=1e-10)
        assert_allclose(totals[i], world)
        assert np.linalg.norm(world) <= limits[i] + 1e-10
    again, totals = collector.resolve(response, False, None)
    assert not totals
    assert_allclose(again, actual)


def test_drive_and_sensor_share_sticking_reactions(tmp_path):
    from src.python_modelica.projects import ProjectStore
    from src.python_modelica.simulations.runner import _load_simulator, record
    from tests.support.circuits import circuit

    pytest.importorskip("pybind11")
    if not shutil.which("cmake"):
        pytest.skip("CMake is required to compile the C++ kernels")
    data = circuit("TInterface1", "F1", "Body1", "Fixed1", "Ref1", "ContactForce1", "Fixed2",
                   "FixedTranslation1", "MBS1", wires=[
                       ("F1.p", "TInterface1.p"), ("F1.n",
                                                   "Ref1.p"), ("Ref1.p", "TInterface1.n"),
                       ("Fixed1.frame_b", "TInterface1.frame_a"), ("TInterface1.frame_b",
                                                                   "FixedTranslation1.frame_a"),
                       ("FixedTranslation1.frame_b",
                        "Body1.frame_a"), ("Body1.frame_a", "MBS1.p"),
                       ("MBS1.n", "ContactForce1.frame_a"), ("Fixed2.frame_b",
                                                             "ContactForce1.frame_b"),
                   ])
    data["settings"].update(time_step=.001, end_time=.003,
                            gravity=10., simulation_mode="cpp")
    port, force, _, _, _, contact, _, offset, _ = data["blocks"]
    port["parameters"].update(nx=1., ny=0., nz=0., delaySteps=0)
    force["parameters"]["F"] = 3.
    offset["parameters"].update(offset_x=0., offset_y=0., offset_z=-.00025)
    contact["parameters"].update(k=10000., v_static=.001, mu_static=.5)
    ProjectStore(tmp_path).create("", "contact", data)
    simulator = _load_simulator(tmp_path / "contact")
    module = simulator._cpp.module
    module.coupled = Mock(wraps=module.coupled)
    y = record(simulator).variables
    assert any(call.args[1].shape == (2, 9)
               for call in module.coupled.call_args_list)
    assert_allclose(y["ContactForce1_fx"], -3., atol=1.e-10)
    assert_allclose(y["MBS1_fx"], 3., atol=1.e-10)
    assert_allclose(y["Body1_vx"], 0., atol=1.e-12)
