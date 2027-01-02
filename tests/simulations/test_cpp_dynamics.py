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
from src.python_modelica.simulations.road import pack_surface
from .test_multibody import part, run


def _loop():
    # The return spring acts on a cut joint, not on the tree coordinate.
    return MultibodySystem([
        part("Fixed", 0), part("Revolute", 1, name="Hinge",
                               initial=dict(phi=4)), part("Body", 1),
        part("Revolute", 0, parent=1, name="Return",
             k=4, d=4, initial=dict(phi=-4)),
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
        part("WorldForce", 6, name="Push", fz=2), part(
            "WorldForce", 6, name="Lift", fz=4),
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
        loads = {node: frame.load(
            inputs) for node, frame in reference.frames.items() if frame.sources}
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
        assert_allclose(loaded[1], reference.dynamics(
            y, loads)[1], rtol=1e-12, atol=1e-12)
        # Evaluating loads must not modify the preceding projection result.
        assert_allclose(rhs, expected[1], rtol=1e-12, atol=1e-12)


def test_concurrent_models_keep_their_inertias_and_own_result_arrays(module):
    systems = [_bind(module, _arm(mass)) for mass in (1., 4.)]
    states = np.random.default_rng(14).normal(
        size=(8, len(systems[0].state.y)))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(lambda s, y: s.dynamics(y, {}), systems * 4, states))
    references = [_arm(mass) for mass in (1., 4.)]
    for system, y, (mass, rhs, _, _) in zip(references * 4, states, results, strict=True):
        a, b, _, _ = system.dynamics(y, {})
        assert_allclose(mass, a, rtol=1e-12, atol=1e-12)
        assert_allclose(rhs, b, rtol=1e-12, atol=1e-12)


def test_axisymmetric_body_has_no_gyroscopic_torque_along_its_axis(module):
    # A small residual torque would be amplified by the tiny axial inertia.
    body = part("Body", 1, I_11=1e-8, I_22=1.,
                I_33=1., initial=dict(wy=200, wz=500))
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
    center = acceleration[:3] + \
        np.cross(alpha, arm) + np.cross(w, np.cross(w, arm))
    assert_allclose(center, system.gravity, atol=1e-12)
    assert_allclose(inertia @ alpha + np.cross(w, inertia @ w), 0., atol=1e-12)


@pytest.mark.parametrize("sign", [-1, 1])
def test_spherical_spring_uses_short_rotation_with_native_kinematics(module, sign):
    initial = dict(qw=5 * sign, qx=3 * sign, qy=-4 * sign, wx=-1, wy=.5, wz=2)
    joint = part("Spherical", 1, initial=initial, k=2, d=3)
    system = _bind(module, MultibodySystem([joint, part("Body", 1)], 0.))
    assert system._tree_motions is not None
    mass, rhs, _, _ = system.dynamics(system.state.y, {})
    assert_allclose(mass, np.eye(3), atol=1e-14)
    assert_allclose(
        rhs, -pi * np.array([.6, -.8, 0]) - 3 * np.array([-1, .5, 2]))


@pytest.mark.parametrize("count,damping,tension", [(1, 0., 0), (5, .05, 0), (16, .003, 1)])
def test_beam_wrenches_and_projection_share_the_same_native_kernel(module, count, damping, tension):
    # The attachment has a moving lever arm. The module was compiled for a
    # rigid mechanism and the number of sections is supplied at run time.
    parts = [
        part("Body", 0), part("Revolute", 1, nx=1, ny=-2),
        part("FixedTranslation", 2, parent=1, offset_x=.2, offset_z=.3),
        part("FlexibleBeam", 3, parent=2, length=1.5, elements=count,
             EA=370., GA1=23., GA2=33., EI1=.8, EI2=.7, GJ=.36, kappa1=.2, kappa2=-.4, kappa3=.9,
             damping=damping, tensionOnly=tension),
    ]
    reference = MultibodySystem(parts, 0.)
    system = _bind(module, MultibodySystem(parts, 0.))
    native = system.beams[0]
    native.material.evaluate = Mock(
        side_effect=AssertionError("Unexpected Python beam evaluation"))
    states = np.random.default_rng(103).normal(size=(len(system.state.y), 5)).T
    for y in states:
        u = y[system.state.split:]
        rhs = np.linspace(-1., 1., system.n)
        expected_rhs = rhs.copy()
        expected = reference.beams[0].evaluate(
            reference.motions(y), u, expected_rhs)
        poses = system.motions(y)
        for loads in (rhs, None):
            actual = native.evaluate(poses, u, loads)
            for value, target in zip(actual, expected, strict=True):
                assert_allclose(value, target, rtol=1e-12, atol=1e-11)
        assert_allclose(rhs, expected_rhs, rtol=1e-12, atol=1e-11)


def test_native_beam_handles_quaternion_sign_tie_and_slack(module):
    system = _bind(module, MultibodySystem([
        part("Fixed", 0), part("FlexibleBeam", 1, elements=1, length=1., damping=.1,
                               tensionOnly=1, EA=400., GJ=2.),
    ], 0.))
    state = system.state
    q, v = state.bases[1]
    # A half turn about the axis has the same positive principal log under
    # either quaternion sign. Unloading and slack cannot produce compression.
    for sign in (-1., 1.):
        for length, speed, tension in [(.9, 2., 0.), (1.1, -2., 0.), (1.1, 1., 80.)]:
            state.y[q] = (0., 0., length, 0., 0., 0., sign)
            u = state.y[state.split:]
            u[v][2] = speed
            f, torque, energy, _ = system.beams[0].evaluate(
                system.motions(state.y), u)
            assert_allclose(f[:, 2], [tension, -tension])
            assert_allclose(torque[:, 2], [2 * pi, -2 * pi])
            assert energy == pytest.approx(pi**2 + (2. if length > 1 else 0.))


def test_native_beam_validates_shared_frames_and_in_place_loads(module):
    properties = (1., [2., 2., 5.], [1., 1., 1.], [0., 0., 0.], .1, False)
    with pytest.raises(ValueError):
        module.prepare_beam(2, [0, 2], *properties)
    evaluate = module.prepare_beam(2, [0, 1], *properties)
    frames = np.zeros((2, 16 + 6 * 2))
    frames[:, 3] = 1.
    u = np.zeros(2)
    with pytest.raises(ValueError):
        evaluate(frames[:1], u, None)
    with pytest.raises(ValueError):
        evaluate(frames, u[:1], None)
    with pytest.raises(ValueError):
        evaluate(frames, u, np.zeros(3))
    with pytest.raises(TypeError):
        evaluate(frames, u, np.zeros(4)[::2])


def _check_tire_batch(module, parts):
    reference = MultibodySystem(parts, 9.80665)
    system = _bind(module, MultibodySystem(parts, 9.80665))
    batch = system._tire_batch = Mock(wraps=system._tire_batch)
    for tire in system.tires:
        tire.load = Mock(side_effect=AssertionError(
            "Unexpected Python tire evaluation"))
        if tire.mesh is not None:
            tire.mesh.contact = Mock(side_effect=AssertionError(
                "Unexpected Python road lookup"))
        if tire.slip_state is not None:
            system.state.y[tire.slip_state] = -.035
        if tire.angle_state is not None:
            system.state.y[tire.angle_state] = .018
    reference.state.y[:] = system.state.y

    # Trial states may be non-contiguous columns from a numerical Jacobian.
    y = np.column_stack((system.state.y, np.zeros_like(system.state.y)))[:, 0]
    assert_allclose(system.rates(y, {}), reference.rates(
        y, {}), atol=1e-9, rtol=1e-12)
    batch.assert_called_once()
    batch.reset_mock()
    sample = system.sample_dynamics({}, 0.)
    expected = reference.sample_dynamics({}, 0.)
    assert_allclose(
        sample.equations[1], expected.equations[1], atol=1e-9, rtol=1e-12)
    for name, values in expected.tires.items():
        # World wrenches for sensors and local signals for the controller.
        for actual, target in zip(sample.tires[name], values, strict=True):
            assert_allclose(actual, target, atol=1e-9, rtol=1e-12)
    cached = system.observations(sample=sample)
    batch.assert_called_once()
    assert cached == system.observations()
    signals = system.sample()
    assert signals == pytest.approx(reference.sample(), abs=1e-9, rel=1e-12)
    return signals


@pytest.mark.parametrize("speed", [-9., 0., 1., 12.])
def test_mixed_tires_share_one_batch_and_react_on_a_moving_road(module, speed):
    parts = [
        part("Body", 0, name="Road", m=300, lengthX=5., lengthY=3., lengthZ=.2,
             initial=dict(vx=1., vy=.2, wx=.1, wz=-.3)),
        # The reaction connector and the road geometry have different origins.
        part("FixedTranslation", 1, offset_x=.4, offset_z=.7),
        part("MagicFormulaTire3D", 2, parent=1, D=.8, Dy=1.1),
        part("FialaTire3D", 3, parent=1, relaxationX=.25, camberStiffness=340.),
        part("BrushTire3D", 4, parent=1, relaxationX=.4,
             relaxationY=.2, nominalLoad=3000.),
    ]
    for i in (2, 3, 4):
        parts.append(part("Body", i, name=f"Hub{i}", m=20.,
                          initial=dict(x=i, y=1., z=.48, qx=.03, qz=-.1, vx=speed, vy=.8, wy=36., wz=.1)))
    signals = _check_tire_batch(module, parts)
    assert all(signals[kind + "Tire3D_fz"] >
               0 for kind in ("MagicFormula", "Fiala", "Brush"))


def test_unconnected_ground_and_finite_drum_in_the_same_batch(module):
    parts = [
        part("Body", 1, name="Hub", initial=dict(
            x=.1, y=.1, z=.48, vx=.99, wy=1.)),
        part("MagicFormulaTire3D", 1, groundZ=.2),
        part("Body", 2, name="Drum", shape=1,
             lengthX=4., lengthY=2., lengthZ=.2),
        part("Fixed", 2),
        part("FialaTire3D", 1, parent=2, relaxationY=.5),
        part("Body", 3, name="Roller", initial=dict(
            x=2., y=1., z=.48, vx=4., wy=30.)),
        part("BrushTire3D", 3, parent=2),
    ]
    signals = _check_tire_batch(module, parts)
    assert signals["MagicFormulaTire3D_fz"] > 0
    assert signals["FialaTire3D_fz"] == 0
    assert signals["BrushTire3D_fz"] > 0


def test_tire_output_names_do_not_trigger_dynamics_before_native_binding(module):
    probe = dict(name="Probe", type="MultiBodySensor", node=1,
                 ref=0, downstream=[("Wheel", "frame_b")])
    system = MultibodySystem([
        part("Body", 1, initial=dict(z=-.001)), part("Fixed", 0),
        part("ContactForce", 0, parent=1, v_static=.001),
        part("BrushTire3D", 1, parent=2, name="Wheel", groundZ=-.3), probe,
    ], 9.80665)
    system.tires[0].load = Mock(side_effect=AssertionError(
        "Unexpected Python tire evaluation"))
    names = tuple(system.sample(names_only=True))
    signals = _bind(module, system).sample()
    assert tuple(signals) == names
    assert signals["Probe_fz"] == -signals["Wheel_fz"] < 0


def test_fixed_tire_reports_preload_without_generalized_speeds(module):
    system = _bind(module, MultibodySystem([
        part("Fixed", 1), part("Body", 1, initial=dict(z=.28)),
        part("MagicFormulaTire3D", 1, name="Wheel"),
    ], 0.))
    assert system.n == 0
    system.tires[0].load = Mock(side_effect=AssertionError(
        "Unexpected Python tire evaluation"))
    assert system.sample()["Wheel_fz"] == pytest.approx(4000.)


def test_native_tire_rejects_invalid_frames_and_in_place_outputs(module):
    system = _bind(module, MultibodySystem(
        [part("Body", 1), part("FialaTire3D", 1, relaxationY=.4)], 0.))
    evaluate, y = system._tire_batch, system.state.y
    frames = system.motions(y).data
    with pytest.raises(ValueError):
        evaluate(frames[:0], y, None, None, True)
    with pytest.raises(ValueError):
        evaluate(frames, y, np.empty_like(y[:-1]), None, False)
    with pytest.raises(TypeError):
        evaluate(frames, y, None, np.zeros(2 * system.n)[::2], False)


def test_tires_share_a_banked_road_with_edges_and_an_overpass(module):
    # Two different grades, opposite winding, with a second deck 3 m higher.
    points = np.array([[-2, -1, 0], [2, -1, .5], [2, 1, .7], [-2, 1, .4]])
    triangles = points[[[0, 1, 2], [0, 3, 2]]]
    upper = triangles * [.5, 1., 1.] + [0, 0, 3]
    road = part("Body", 0, name="Road", shape=3)
    road.update(mesh_points=points, road_surface=pack_surface(
        np.vstack((triangles, upper))))
    parts = [road, part("Fixed", 0)]
    for i, (x, y, z) in enumerate([(0., 0., .62), (0., 0., 3.62), (-2.02, -.55, .35), (1.99, -.4, .84)], 1):
        parts.extend([part("Body", i, name=f"Hub{i}", initial=dict(x=x, y=y, z=z, vx=8., wy=30.)),
                      part("BrushTire3D", i, name=f"Tire{i}", parent=0)])
    signals = _check_tire_batch(module, parts)
    # Projection onto the bank moves the third patch onto the road and the fourth off.
    assert all(signals[f"Tire{i}_fz"] > 0 for i in (1, 2, 3))
    assert signals["Tire4_fz"] == 0


@pytest.mark.parametrize("sign", [-1, 1])
def test_thrust_and_drag_at_a_moving_offset_hub(module, sign):
    propeller = part("Revolute", 2, parent=1, D=.5, rho=1.2, CT=.1, CQ=.03,
                     initial=dict(w=sign * 2 * pi * 40))
    propeller["interface"] = "PropellerForce"
    system = _bind(module, MultibodySystem([
        part("Body", 0, name="Base", initial=dict(qw=1, qy=1)),
        part("FixedTranslation", 1, offset_y=.2), propeller, part(
            "Body", 2, name="Blade"),
    ], 0.))
    _, rhs, _, _ = system.dynamics(system.state.y, {})
    # The axis is world X. The thrust also creates a moment about Z,
    # while the drag acts on both the floating base and the shaft.
    thrust = .1 * 1.2 * 40**2 * .5**4
    drag = -sign * .03 * 1.2 * 40**2 * .5**5
    assert_allclose(
        rhs, [thrust, 0, 0, drag, 0, -.2 * thrust, drag], atol=1e-12)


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
    # Identity orientation, unit X translation.
    frame[0, 3] = frame[0, 16] = 1.
    mass, rhs = assemble(frame, np.zeros(3), [], None)
    assert_allclose(mass, [[1.]])
    assert_allclose(rhs, [0.])
    with pytest.raises(ValueError):
        module.prepare_assembly(1, 1, 1, [(0, inertia[:5], *body[2:])], [], [])
    with pytest.raises(ValueError):
        module.prepare_assembly(1, 1, 1, [], [(1, 0, False, [2.], [0.])], [])
    with pytest.raises(ValueError):
        module.prepare_assembly(
            1, 1, 1, [], [], [(0, 0, -1, (0., 0., 1.), 1., .1)])
