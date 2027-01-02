"""Compare batched loop constraints with the per-joint reference equations."""

from concurrent.futures import ThreadPoolExecutor
import shutil
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations.cpp import MatrixProgram
from src.python_modelica.simulations.multibody import MultibodySystem
from .test_multibody import part


def _support():
    probe = dict(name="Probe", type="MultiBodySensor", node=2, ref=None,
                 downstream=[("BallB", "frame_b")])
    return MultibodySystem([
        part("Fixed", 1), part("FixedTranslation", 2, parent=1, offset_x=1),
        part("Spherical", 3, parent=1, name="BallA"),
        part("Spherical", 2, parent=3, name="BallB", offset_x=1),
        part("Body", 3), part("WorldTorque", 3, ty=5), probe,
    ], 0.)


@pytest.fixture(scope="module")
def module(tmp_path_factory):
    pytest.importorskip("pybind11")
    if not shutil.which("cmake"):
        pytest.skip("CMake is required to compile the C++ kernels")
    program = MatrixProgram(tmp_path_factory.mktemp("constraints"), [], {}, {})
    program.compile(_support(), None)
    return program.module


def _bind(module, system):
    system.bind_cpp(SimpleNamespace(**vars(module)))
    return system


def _mixed(stiffness):
    # Driven axes keep both moving branches in the tree. All eight types
    # of return link close at zero, with nonzero offsets and a rotated mount.
    left = part("Revolute", 1, name="Left", nx=1, ny=2, nz=-1)
    slide = part("Prismatic", 2, name="Slide", nx=2, ny=1, nz=-1)
    right = part("Revolute", 3, parent=2, name="Right", nx=-2, ny=1, nz=3)
    left["interface"] = right["interface"] = "RotationalMultibodyInterface"
    slide["interface"] = "TranslationalMultibodyInterface"
    arm = dict(offset_x=.2, offset_y=-.3, offset_z=.5)
    turn = dict(nx=1, ny=1, nz=-2, angle=.6)
    return MultibodySystem([
        part("Fixed", 0), left, slide, right, part(
            "Body", 1, name="A"), part("Body", 3, name="B"),
        part("FixedTranslation", 4, parent=3, name="Mount", **arm),
        part("FixedRotation", 5, parent=3, name="MountRotation", **turn),
        part("FixedTranslation", 4, parent=1, **arm),
        part("FixedRotation", 5, parent=1, **turn),
        part("Prismatic", 4, parent=1, **arm, k=stiffness, d=2),
        part("Revolute", 4, parent=1, **arm,
             nx=1, ny=-2, nz=2, k=stiffness, d=3),
        part("Cylindrical", 4, parent=1, **arm,
             k_s=stiffness, d_s=.5, k_phi=stiffness, d_phi=4),
        part("Universal", 4, parent=1, **arm,
             k1=stiffness, d1=.5, k2=stiffness, d2=5),
        part("Planar", 4, parent=1, **arm, k_s=stiffness,
             d_s=.7, k_phi=stiffness, d_phi=1.7),
        part("Spherical", 4, parent=1, **arm, k=stiffness, d=1.3),
    ], 0.)


def _evaluate(system, y):
    rhs = np.arange(system.n, dtype=float) + .7
    rows = system._constraints(system.motions(
        y), y[system.state.split:], rhs=rhs, dt=.08)
    return (*rows, rhs)


def _compare(actual, expected):
    for result, reference in zip(actual, expected, strict=True):
        assert_allclose(result, reference, atol=1e-11, rtol=1e-11)


@pytest.mark.parametrize("stiffness", [0., 3.])
def test_all_cut_types_share_one_call_for_dynamics_and_one_for_projection(module, stiffness):
    reference = _mixed(stiffness)
    system = _bind(module, _mixed(stiffness))
    assert len(system.cuts) == 8
    batch = system.cpp.constraints = Mock(wraps=system.cpp.constraints)
    # Radau can evaluate a strided state away from the constraint manifold.
    states = np.random.default_rng(142).normal(
        scale=.3, size=(len(system.state.y), 4)).T
    for y in states:
        u = y[system.state.split:]
        assert not u.flags.c_contiguous
        expected = _evaluate(reference, y)
        _compare(_evaluate(system, y), expected)
        batch.assert_called_once()
        batch.reset_mock()
        _compare(system._constraints(system.motions(y), u), expected[:3])
        batch.assert_called_once()
        batch.reset_mock()


def test_concurrent_loops_keep_their_coefficients_and_result_arrays(module):
    systems = [_bind(module, _mixed(k)) for k in (0., 4.)]
    states = np.random.default_rng(24).normal(
        scale=.2, size=(8, len(systems[0].state.y)))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_evaluate, systems * 4, states))
    references = [_mixed(k) for k in (0., 4.)]
    for system, y, result in zip(references * 4, states, results, strict=True):
        _compare(result, _evaluate(system, y))


def test_reversed_cut_spring_predicts_turns_without_accepting_trial_states(module):
    system = _bind(module, MultibodySystem([
        part("Fixed", 0), part("Revolute", 1,
                               name="Hinge", initial=dict(phi=3., w=8.)),
        part("Body", 1), part("Revolute", 0, parent=1,
                              name="Return", initial=dict(phi=-3.), k=4, d=2),
    ], 0.))
    cut, = system.cuts
    trial = np.array([7.8, 8.])
    # After 0.6 s the shaft has turned by more than half a revolution.
    for dt, angle in ((.6, 7.8), (0., 7.8 - 2 * np.pi), (.6, 7.8)):
        rhs = np.zeros(1)
        system._constraints(system.motions(trial), trial[1:], rhs=rhs, dt=dt)
        assert_allclose(rhs, [-4 * angle - 16], atol=1e-11)
        assert_allclose(cut.previous, [-3.])
        assert_allclose(cut.velocity, [-8.])
    system._observe_cuts(trial, .6)
    assert_allclose(cut.previous, [-7.8])


def test_redundant_ball_joint_rows_preserve_support_reaction(module):
    reference = _support()
    system = _bind(module, _support())
    assert system.rank == 2
    # Spherical tree motion normalizes the quaternion before packing frames.
    trial = np.array([2., 1., -.7, .8, 1., .4, -.5])
    _compare(_evaluate(system, trial), _evaluate(reference, trial))
    actual, expected = system.sample(), reference.sample()
    for key in expected:
        if key.startswith("Probe_"):
            assert_allclose(actual[key], expected[key], atol=1e-11)
    assert_allclose([actual["Probe_fz"], actual["Probe_power"]], [
                    5., 0.], atol=1e-11)


def test_native_constraint_plan_owns_rows_and_validates_buffers(module):
    coefficients = np.eye(3, 12)
    target = np.zeros(3)
    dampers = [((1., 0., 0.), (0., 0., 0.), 2.)]
    prepare = module.prepare_constraints
    with pytest.raises(ValueError, match="frame index"):
        prepare(1, 2, [(0, 2, coefficients, target, dampers)])
    with pytest.raises(ValueError, match="joint constraint shape"):
        prepare(1, 2, [(0, 1, coefficients[:, :-1], target, dampers)])
    batch = prepare(1, 2, [(0, 1, coefficients, target, dampers)])
    coefficients.fill(0.)
    target.fill(1.)
    poses = np.zeros((2, 22))
    poses[:, 3] = 1.
    poses[1, 0] = 2.
    poses[1, 16] = 1.
    u = np.array([3.])
    rhs = np.array([1.])
    gap, jac, bias = batch(poses, u, rhs)
    assert_allclose(gap, [2., 0., 0.])
    assert_allclose(jac[:, 0], [1., 0., 0.])
    assert_allclose(bias, 0.)
    assert_allclose(rhs, [-5.])
    with pytest.raises(ValueError, match="frame shape"):
        batch(poses[:1], u, None)
    with pytest.raises(ValueError, match="speed shape"):
        batch(poses, u[:, None], None)
    with pytest.raises(TypeError, match="float64"):
        batch(poses, u, rhs.astype(np.float32))
    rhs.flags.writeable = False
    with pytest.raises(ValueError):
        batch(poses, u, rhs)
    poses[1, 0] = np.inf
    with pytest.raises(FloatingPointError):
        batch(poses, u, None)
