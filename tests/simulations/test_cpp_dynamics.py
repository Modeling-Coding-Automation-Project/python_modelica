"""Check native assembly independently of the acceleration solver."""

from concurrent.futures import ThreadPoolExecutor
from math import exp, pi
import shutil
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
from numpy.testing import assert_allclose
import pytest
from scipy.spatial.transform import Rotation

from src.python_modelica.simulations.cpp import MatrixProgram
from src.python_modelica.simulations.multibody import MultibodySystem
from .test_multibody import part, run


def _loop():
    # The return spring acts on a cut joint, not on the tree coordinate.
    return MultibodySystem([
        part("Fixed", 0), part("Revolute", 1, name="Hinge", initial=dict(phi=4)), part("Body", 1),
        part("Revolute", 0, parent=1, name="Return", k=4, d=4, initial=dict(phi=-4)),
    ], 0.)


@pytest.fixture(scope="module")
def module(tmp_path_factory):
    pytest.importorskip("pybind11")
    if not shutil.which("cmake"):
        pytest.skip("CMake is required to compile the C++ kernels")
    program = MatrixProgram(tmp_path_factory.mktemp("assembly"), [], {}, {})
    program.compile(_loop(), None)
    return program.module


def _bind(module, system):
    # Only the cut-joint test uses the fixed-size solver. Assembly itself
    # must work for different model sizes with the same compiled extension.
    system.bind_cpp(SimpleNamespace(**vars(module)))
    return system


def _arm(mass=2.):
    return MultibodySystem([
        part("Body", 8, name="Base", m=mass, r_CM_y=-.2),
        part("Prismatic", 4, parent=8, nx=1, ny=-2, k=3, d=.7, offset_z=.9),
        part("Revolute", 3, parent=4, ny=2, k=.3, d=.4, offset_y=.2),
        part("Body", 3, name="Rotor", r_CM_x=.3, r_CM_y=-.1, r_CM_z=.4,
             I_11=2, I_22=3, I_33=4, I_21=.2, I_31=-.3, I_32=.1),
        part("Body", 3, name="Payload", m=3, r_CM_z=.7),
        part("FixedTranslation", 6, parent=3, offset_x=-.8),
        part("WorldForce", 6, name="Push", fz=2), part("WorldForce", 6, name="Lift", fz=4),
        part("WorldTorque", 3, name="Turn", tx=1),
        part("Fixed", 1), part("Body", 1, name="Ground", m=1000),
    ], 9.80665)


def test_each_assembly_uses_one_call_for_all_bodies_and_live_loads(module):
    reference = _arm()
    system = _bind(module, _arm())
    assemble = system.cpp.assembly = Mock(wraps=system.cpp.assembly)
    # Mimic a strided Radau state. The two bodies on the moving shaft
    # share a frame, but the force acts at a separate massless attachment.
    states = np.random.default_rng(42).normal(size=(len(system.state.y), 5)).T
    for i, y in enumerate(states):
        inputs = {"Push_fx": i - 2., "Turn_ty": 3. * i}
        loads = {node: frame.load(inputs) for node, frame in reference.frames.items() if frame.sources}
        expected = reference._mass(reference.motions(y))
        mass, rhs = system._mass(system.motions(y))
        assemble.assert_called_once()
        assemble.reset_mock()
        assert_allclose(mass, expected[0], rtol=1e-12, atol=1e-12)
        assert_allclose(rhs, expected[1], rtol=1e-12, atol=1e-12)
        assert_allclose(mass, mass.T, atol=1e-12)
        assert np.linalg.eigvalsh(mass).min() > 0

        loaded = system.dynamics(y, loads)
        assemble.assert_called_once()
        assemble.reset_mock()
        assert_allclose(loaded[0], mass, rtol=1e-12, atol=1e-12)
        assert_allclose(loaded[1], reference.dynamics(y, loads)[1], rtol=1e-12, atol=1e-12)
        # Evaluating loads must not modify the preceding projection result.
        assert_allclose(rhs, expected[1], rtol=1e-12, atol=1e-12)


def test_concurrent_models_keep_their_inertias_and_own_result_arrays(module):
    systems = [_bind(module, _arm(mass)) for mass in (1., 4.)]
    states = np.random.default_rng(14).normal(size=(8, len(systems[0].state.y)))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda s, y: s.dynamics(y, {}), systems * 4, states))
    references = [_arm(mass) for mass in (1., 4.)]
    for system, y, (mass, rhs, _, _) in zip(references * 4, states, results, strict=True):
        a, b, _, _ = system.dynamics(y, {})
        assert_allclose(mass, a, rtol=1e-12, atol=1e-12)
        assert_allclose(rhs, b, rtol=1e-12, atol=1e-12)


def test_axisymmetric_body_has_no_gyroscopic_torque_along_its_axis(module):
    # A small residual torque would be amplified by the tiny axial inertia.
    body = part("Body", 1, I_11=1e-8, I_22=1., I_33=1., initial=dict(wy=200, wz=500))
    system = _bind(module, MultibodySystem([body], 0.))
    _, rhs, _, _ = system.dynamics(system.state.y, {})
    assert rhs[3] == 0.


def test_tumbling_free_body_preserves_angular_momentum_about_its_center(module):
    body = part("Body", 1, m=3, r_CM_x=.2, r_CM_y=-.6, r_CM_z=.5,
                I_11=2, I_22=3, I_33=4, I_21=.2, I_31=-.3, I_32=.1,
                initial=dict(qw=2, qx=1, qy=-2, qz=1, wx=1, wy=-2, wz=.5))
    system = _bind(module, MultibodySystem([body], 9.80665))
    mass, rhs, _, _ = system.dynamics(system.state.y, {})
    acceleration = np.linalg.solve(mass, rhs)
    rotation = Rotation.from_quat([1, -2, 1, 2]).as_matrix()
    inertia = rotation @ [[2, .2, -.3], [.2, 3, .1], [-.3, .1, 4]] @ rotation.T
    arm = rotation @ [.2, -.6, .5]
    w, alpha = np.array([1., -2., .5]), acceleration[3:]
    center = acceleration[:3] + np.cross(alpha, arm) + np.cross(w, np.cross(w, arm))
    assert_allclose(center, system.gravity, atol=1e-12)
    assert_allclose(inertia @ alpha + np.cross(w, inertia @ w), 0., atol=1e-12)


@pytest.mark.parametrize("sign", [-1, 1])
def test_spherical_spring_uses_short_rotation_with_native_kinematics(module, sign):
    initial = dict(qw=5*sign, qx=3*sign, qy=-4*sign, wx=-1, wy=.5, wz=2)
    joint = part("Spherical", 1, initial=initial, k=2, d=3)
    system = _bind(module, MultibodySystem([joint, part("Body", 1)], 0.))
    assert system._tree_motions is not None
    mass, rhs, _, _ = system.dynamics(system.state.y, {})
    assert_allclose(mass, np.eye(3), atol=1e-14)
    assert_allclose(rhs, -pi * np.array([.6, -.8, 0]) - 3 * np.array([-1, .5, 2]))


@pytest.mark.parametrize("sign", [-1, 1])
def test_thrust_and_drag_at_a_moving_offset_hub(module, sign):
    propeller = part("Revolute", 2, parent=1, D=.5, rho=1.2, CT=.1, CQ=.03,
                     initial=dict(w=sign * 2*pi*40))
    propeller["interface"] = "PropellerForce"
    system = _bind(module, MultibodySystem([
        part("Body", 0, name="Base", initial=dict(qw=1, qy=1)),
        part("FixedTranslation", 1, offset_y=.2), propeller, part("Body", 2, name="Blade"),
    ], 0.))
    _, rhs, _, _ = system.dynamics(system.state.y, {})
    # The axis is world X. The thrust also creates a moment about Z,
    # while the drag acts on both the floating base and the shaft.
    thrust = .1 * 1.2 * 40**2 * .5**4
    drag = -sign * .03 * 1.2 * 40**2 * .5**5
    assert_allclose(rhs, [thrust, 0, 0, drag, 0, -.2 * thrust, drag], atol=1e-12)


def test_cut_spring_does_not_enter_the_tree_load_twice(module):
    result = run(_bind(module, _loop()))
    assert_allclose([result["Hinge_phi"], result["Hinge_w"], result["Return_phi"], result["Return_w"]],
                    4 * exp(-2) * np.array([3, -4, -3, 4]), rtol=0, atol=1e-8)


def test_native_assembly_rejects_invalid_frame_and_load_buffers(module):
    system = _bind(module, _arm())
    assemble = system.cpp.assembly
    frames = np.zeros((len(system.frames), 16 + 6 * system.n))
    frames[:, 3] = 1.
    zero = np.zeros(3)
    assemble(frames, zero, [], system.state.y)
    with pytest.raises(ValueError):
        assemble(frames[:, :-1], zero, [], system.state.y)
    with pytest.raises(ValueError):
        assemble(frames, zero[:2], [], system.state.y)
    with pytest.raises(ValueError):
        assemble(frames, zero, [], system.state.y[:-1])
    with pytest.raises((ValueError, IndexError)):
        assemble(frames, zero, [(len(frames), zero, zero)], system.state.y)
    with pytest.raises((ValueError, TypeError)):
        assemble(frames, zero, [(0, zero, zero[:2])], system.state.y)
    with pytest.raises(FloatingPointError):
        assemble(frames, zero, [(0, [np.inf, 0., 0.], zero)], system.state.y)


def test_native_plan_copies_inertias_and_validates_indices(module):
    inertia = np.eye(6)
    body = (0, inertia, (0., 0., 0.), (1., 1., 1., 0., 0., 0.))
    assemble = module.prepare_assembly(1, 1, 1, [body], [], [])
    inertia.fill(0.)
    frame = np.zeros((1, 22))
    frame[0, 3] = frame[0, 16] = 1.  # Identity orientation, unit X translation.
    mass, rhs = assemble(frame, np.zeros(3), [], None)
    assert_allclose(mass, [[1.]])
    assert_allclose(rhs, [0.])
    with pytest.raises(ValueError):
        module.prepare_assembly(1, 1, 1, [(0, inertia[:5], *body[2:])], [], [])
    with pytest.raises(ValueError):
        module.prepare_assembly(1, 1, 1, [], [(1, 0, False, [2.], [0.])], [])
    with pytest.raises(ValueError):
        module.prepare_assembly(1, 1, 1, [], [], [(0, 0, -1, (0., 0., 1.), 1., .1)])
