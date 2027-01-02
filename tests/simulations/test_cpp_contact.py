"""Compare the native contact batch with the same poses in the reference solver."""

from concurrent.futures import ThreadPoolExecutor
import math
import shutil
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations import contact
from src.python_modelica.simulations.cpp import MatrixProgram
from src.python_modelica.simulations.multibody import MultibodySystem
from tests.simulations.test_contact import mechanism, pair
from tests.simulations.test_multibody import part
from tests.simulations.test_static_friction import box_on_floor


@pytest.fixture(scope="module")
def module(tmp_path_factory):
    pytest.importorskip("pybind11")
    if not shutil.which("cmake"):
        pytest.skip("CMake is required to compile the C++ kernels")
    program = MatrixProgram(tmp_path_factory.mktemp("contacts"), [], {}, {})
    program.compile(mechanism(pair(0, "Body2")), None)
    return program.module


def model(shape, floor="box", *, reverse=False, x=0., z=-.04, k=12000):
    data = pair(shape, "Fixed1" if floor == "plane" else "Body2")
    body, ground, block = data["blocks"]
    if shape != 2:
        body["parameters"].update(lengthX=.8, lengthY=.6, lengthZ=.4)
    body["initial"] = dict(x=x, z=z, qw=math.cos(.025),
                           qx=math.sin(.025), vx=.2, vz=-.1, wx=2, wy=.7)
    if floor == "box":
        ground["parameters"].update(lengthX=6, lengthY=6, lengthZ=.1)
        ground["initial"] = dict(x=-3, y=-3, z=-.1, vx=.3, wz=-.1)
    elif floor == "sphere":
        ground["parameters"].update(shape=2)
        ground["initial"] = dict(z=-1, vy=.3)
    block["parameters"].update(
        k=k, c=300, mu=.4, v_small=1 if reverse else .01)
    if reverse:
        for wire in data["connections"]:
            wire["to"]["pin"] = "frame_b" if wire["to"]["pin"] == "frame_a" else "frame_a"
    return mechanism(data)


def evaluate(system, cpp=None, *, on_force=None):
    y = system.state.y
    # Adaptive solvers may supply a strided column.
    speeds = np.column_stack(
        (y[system.state.split:], np.zeros(system.n)))[:, 0]
    rhs = np.linspace(-3., 2., system.n)
    output = {}
    args = system.contacts, system.motions(y), speeds
    contact.evaluate_contacts(*args, rhs, cpp=cpp, on_force=on_force)
    contact.evaluate_contacts(*args, None, output, cpp=cpp)
    return rhs, output


def check(actual, reference):
    assert_allclose(actual[0], reference[0], atol=1e-10, rtol=1e-12)
    assert list(actual[1]) == list(reference[1])
    assert_allclose(list(actual[1].values()), list(
        reference[1].values()), atol=1e-10, rtol=1e-12)


@pytest.mark.parametrize("shape,floor,x", [
    (0, "box", .2), (1, "box", .2), (2, "box", .2), (2, "box", 2.55),
    (0, "plane", .2), (1, "plane", .2), (2, "plane", .2), (2, "sphere", .02),
])
@pytest.mark.parametrize("reverse", [True, False])
def test_supports_moving_frames_in_both_orders(module, monkeypatch, shape, floor, x, reverse):
    system = model(shape, floor, reverse=reverse, x=x)
    cpp = SimpleNamespace(**vars(module))
    system.bind_cpp(cpp)
    expected = evaluate(system)
    assert expected[1]["ContactForce1_fn"] > 0
    monkeypatch.setattr(contact, "contact_points", Mock(
        side_effect=AssertionError("unexpected fallback")))
    check(evaluate(system, cpp), expected)


@pytest.mark.parametrize("options", [{}, {"mu_static": 0., "mu_stribeck": .12}])
@pytest.mark.parametrize("speed,spin", [
    (0., 0.), (.001, 0.), (.002, 0.),
    (0., .002),  # Only the corner on the rotation axis sticks.
])
def test_native_static_and_sliding_points_match_python(module, monkeypatch, speed, spin, options):
    system = box_on_floor(
        load=(1.2, -1.6), velocity=(speed, 0., 0.), spin=spin, viscous=.2, **options)

    def motion_and_forces():
        return system.rates(system.state.y, system.loads({})), system.sample()

    expected = motion_and_forces()
    system.bind_cpp(SimpleNamespace(**vars(module)))
    monkeypatch.setattr(contact, "_evaluate_contacts", Mock(
        side_effect=AssertionError("Python contact")))
    actual = motion_and_forces()
    check(actual, expected)
    y = actual[1]
    assert_allclose(y["ContactForce1_ft"], math.hypot(
        y["ContactForce1_fx"], y["ContactForce1_fy"]))


@pytest.mark.parametrize("x,y,reverse", [
    (0., .205, False), (.15, .16, True), (-.145, .22, False),  # side, cap and rim
    # inside the cylinder, or entirely clear
    (.03, .18, True), (.104, .13, False), (0., 2.1, True),
])
def test_beam_nodes_against_a_moving_cylinder(module, monkeypatch, x, y, reverse):
    # The beam follows Z. The cylinder's axis is X and its center is (x, y, .5).
    a, b = (2, 1) if reverse else (1, 2)
    system = MultibodySystem([
        part("FlexibleBeam", 1, length=1., elements=10, radius=.05),
        part("Body", 2, shape=1, lengthX=.4, lengthY=.4, lengthZ=.25,
             initial=dict(x=x - .125, y=y - .2, z=.7, qw=math.cos(math.pi / 4), qy=math.sin(math.pi / 4))),
        part("ContactForce", b, parent=a, mu=.3, v_small=.05),
    ], 0.)
    state = system.state
    state.y[state.split:] = np.random.default_rng(7).normal(size=system.n)
    expected_points, points = [], []
    expected = evaluate(
        system, on_force=lambda *point: expected_points.append(point))
    if y > 1:
        assert expected[1]["ContactForce_gap"] == pytest.approx(1.85)
    else:
        assert expected[1]["ContactForce_fn"] > 0
    cpp = SimpleNamespace(**vars(module))
    system.bind_cpp(cpp)
    monkeypatch.setattr(contact, "_evaluate_contacts", Mock(
        side_effect=AssertionError("unexpected fallback")))
    check(evaluate(system, cpp, on_force=lambda *point: points.append(point)), expected)
    for (name, *actual), (key, *reference) in zip(points, expected_points, strict=True):
        assert name == key
        assert_allclose(actual, reference, atol=1e-10, rtol=1e-12)
    # A single pass can also supply both the force and the signed gap.
    rhs, output = np.linspace(-3., 2., system.n), {}
    contact.evaluate_contacts(system.contacts, system.motions(
        state.y), state.y[state.split:], rhs, output, cpp=cpp)
    check((rhs, output), expected)


def test_one_call_for_many_blocks_and_pairs_preserves_moments(module):
    system = model(0)
    first, = system.contacts
    body, ground, sign = first.pairs[0]
    roller = model(1).contacts[0].pairs[0][0]
    first.pairs.append((roller, ground, sign))
    second = contact.Contact("Second", dict(
        first.parameters, k=200, c=40), [(body, ground, -sign)])
    system.contacts.append(second)
    expected = evaluate(system)
    cpp = SimpleNamespace(**vars(module))
    system.bind_cpp(cpp)
    nodes, keys, apply = cpp.contact_batch
    run = Mock(wraps=apply)
    cpp.contact_batch = nodes, keys, run
    check(evaluate(system, cpp), expected)
    assert run.call_count == 2  # one for dynamics and one for the observation


def test_opposing_friction_forces_on_a_spinning_box_still_apply_a_torque(module):
    data = pair(0)
    # Rotate around the center of the footprint, not around the frame origin.
    data["blocks"][0]["initial"] = dict(z=-.01, vx=.5, vy=-.5, wz=1.)
    system = mechanism(data)
    expected = evaluate(system)
    system.bind_cpp(SimpleNamespace(**vars(module)))
    actual = evaluate(system, system.cpp)
    check(actual, expected)
    assert_allclose(actual[1]["ContactForce1_ft"], 0., atol=1e-12)
    assert actual[0][-1] < 0.


def check_native_patch(module, monkeypatch, system, count):
    reference, actual = [], []
    expected = evaluate(system, on_force=lambda _, point,
                        force: reference.append((point, force)))
    assert len(reference) == count
    cpp = SimpleNamespace(**vars(module))
    system.bind_cpp(cpp)
    monkeypatch.setattr(contact, "_evaluate_contacts", Mock(
        side_effect=AssertionError("unexpected fallback")))
    check(evaluate(system, cpp, on_force=lambda _, point,
          force: actual.append((point, force))), expected)
    assert_allclose(actual, reference, atol=1e-10, rtol=1e-12)


@pytest.mark.parametrize("x,y,z,yaw,pitch,count", [
    (2.8, 0., -.01, 0., 0., 4), (2.8, 2.9, -.01, 0., 0., 4),  # one side, two sides
    (2.32, 0., -.01, .37, 0., 4),  # reduce a clipped pentagon to four supports
    (2.6, .3, .02, 0., .2, 2),     # tilted body defines the reference normal
])
def test_native_box_overhang_matches_clipped_supports(module, monkeypatch, x, y, z, yaw, pitch, count):
    from scipy.spatial.transform import Rotation

    data = pair(0, "Body2")
    body, floor, _ = data["blocks"]
    body["parameters"].update(lengthX=.8, lengthY=.6, lengthZ=.4)
    qx, qy, qz, qw = Rotation.from_euler("yz", [pitch, yaw]).as_quat()
    body["initial"] = dict(x=x, y=y, z=z, qw=qw, qx=qx,
                           qy=qy, qz=qz, vz=-.12, wx=.3)
    floor["parameters"].update(lengthX=6., lengthY=6., lengthZ=.1)
    floor["initial"] = dict(x=-3., y=-3., z=-.1, vx=.1)
    check_native_patch(module, monkeypatch, mechanism(data), count)


@pytest.mark.parametrize("x,z,angle,count", [
    (.68, .08, 0., 1), (.05, -.47, math.pi,
                        1), (0., .45, 0., 1), (.75, .6, math.pi, 0),
    (.68, .08, math.pi / 2, 1),  # nonparallel axes require the convex solver
])
def test_cylinder_pairs_side_cap_and_clearance(module, monkeypatch, x, z, angle, count):
    from scipy.spatial.transform import Rotation

    data = pair(1, "Body2")
    a, b, _ = data["blocks"]
    a["parameters"].update(lengthX=.6, lengthY=.6, lengthZ=.4)
    b["parameters"].update(shape=1, lengthX=.8, lengthY=.8, lengthZ=.6)
    a["initial"] = dict(x=-.3, y=-.3, z=-.2, wz=.7, vy=.2)
    px, py, pz = [x, 0., z] - \
        Rotation.from_rotvec([angle, 0., 0.]).apply([.4, .4, .3])
    b["initial"] = dict(x=px, y=py, z=pz, vx=-.2, wy=.4,
                        qw=math.cos(angle / 2), qx=math.sin(angle / 2))
    check_native_patch(module, monkeypatch, mechanism(data), count)


@pytest.mark.parametrize("x,count", [(.66, 1), (1.2, 0)])
def test_rotated_ellipsoids_find_common_normal(module, monkeypatch, x, count):
    data = pair(2, "Body2")
    a, b, _ = data["blocks"]
    a["parameters"].update(lengthX=.8, lengthY=.6, lengthZ=.4)
    b["parameters"].update(shape=2, lengthX=.7, lengthY=.8, lengthZ=.6)
    a["initial"] = dict(qw=math.cos(.06), qz=math.sin(.06), vy=.3, wx=.7)
    b["initial"] = dict(x=x, y=.02, z=-.1, vx=-.2, wy=.4)
    check_native_patch(module, monkeypatch, mechanism(data), count)


@pytest.mark.parametrize("gap", [-.001, .001])
def test_convex_skew_box_edges(module, monkeypatch, gap):
    from scipy.spatial.transform import Rotation

    # All six face projections overlap. Two skew edges set the signed distance.
    u = np.ones(3) / np.sqrt(3)
    v = np.array([1., -1., 0.]) / np.sqrt(2)
    w = np.cross(u, v)
    center = np.array([0., .05, -.05]) + gap * \
        np.array([0., 1., -1.]) / np.sqrt(2) - .05 * (v - w)
    rotation = Rotation.from_matrix(np.column_stack((u, v, w)))
    x, y, z = center - rotation.apply([1., .05, .05])
    qx, qy, qz, qw = rotation.as_quat()
    data = pair(0, "Body2")
    a, b, _ = data["blocks"]
    for block in (a, b):
        block["parameters"].update(lengthX=2., lengthY=.1, lengthZ=.1)
    a["initial"] = dict(x=x, y=y, z=z, qw=qw, qx=qx,
                        qy=qy, qz=qz, vz=.1, wx=.3)
    b["initial"] = dict(x=-1., y=-.05, z=-.05, vx=.2)
    check_native_patch(module, monkeypatch, mechanism(data), int(gap < 0.))


@pytest.mark.parametrize("shape,x,z", [(0, 2.5, .1), (2, 2.66, 1.45)])
def test_convex_import_with_file_offset(module, monkeypatch, tmp_path, shape, x, z):
    from tests.simulations.test_surface_contact import TETRAHEDRON, surface_model

    # Contact at the lowest vertex against a box, or the upper face
    # against a sphere. Only the latter needs the generic convex hull.
    system = surface_model(tmp_path, shape=shape, obj=TETRAHEDRON, mode=0,
                           initial=dict(x=x, y=-.5, z=z, vy=.12, wx=.4))
    check_native_patch(module, monkeypatch, system, 1)


def test_unresolved_convex_normal_uses_reference_approximation(module, monkeypatch, tmp_path):
    from tests.simulations.test_surface_contact import TETRAHEDRON, surface_model

    # Exact alignment of the sphere and the lowest vertex reaches the hull
    # refinement limit. A different triangulation would change the moment.
    system = surface_model(tmp_path, shape=2, obj=TETRAHEDRON, mode=0,
                           initial=dict(x=2.5, y=-.5, z=.1, vy=.12, wx=.4))
    expected = evaluate(system)
    cpp = SimpleNamespace(**vars(module))
    system.bind_cpp(cpp)
    assert cpp.contact_batch is not None
    fallback = Mock(wraps=contact._evaluate_contacts)
    monkeypatch.setattr(contact, "_evaluate_contacts", fallback)
    check(evaluate(system, cpp), expected)
    assert fallback.call_count == 2


def test_unsupported_surface_falls_back_once_without_double_applying_the_first_pair(module, monkeypatch, tmp_path):
    from tests.simulations.test_surface_contact import surface_model

    system = surface_model(tmp_path, shape=0)
    mixed, = system.contacts
    floor, body, sign = mixed.pairs[0]
    # The first pair is native. The second needs the triangle-surface path.
    plane = contact.Shape(floor.node, None, "plane", np.zeros(3))
    mixed.pairs.insert(0, (body, plane, sign))
    system.contacts.insert(0, contact.Contact(
        "Before", mixed.parameters, [(body, plane, sign)]))
    system.contacts.append(contact.Contact(
        "After", mixed.parameters, [(body, plane, -sign)]))
    expected = evaluate(system)
    assert expected[1]["Before_fn"] > 0
    cpp = SimpleNamespace(**vars(module))
    system.bind_cpp(cpp)
    fallback = Mock(wraps=contact._evaluate_contacts)
    monkeypatch.setattr(contact, "_evaluate_contacts", fallback)
    check(evaluate(system, cpp), expected)
    assert [call.args[0]
            for call in fallback.call_args_list] == [(mixed,), (mixed,)]


def test_native_and_triangle_surface_share_one_friction_solve(module, tmp_path):
    from tests.simulations.test_surface_contact import surface_model

    system = surface_model(tmp_path, shape=0, initial=dict(
        x=-.4, y=-.5, z=-.001, vx=.0002))
    mesh, = system.contacts
    floor, body, sign = mesh.pairs[0]
    plane = contact.Shape(floor.node, None, "plane", np.zeros(3))
    parameters = dict(mesh.parameters, mu_static=.5, v_static=.001)
    system.contacts = [contact.Contact("Mesh", parameters, mesh.pairs),
                       contact.Contact("Plane", parameters, [(body, plane, -sign)])]
    system.static_friction = True
    expected = system.sample()
    cpp = SimpleNamespace(**vars(module))
    system.bind_cpp(cpp)
    assert cpp.contact_batch is not None
    cpp.motion_12 = Mock(wraps=cpp.motion_12)
    actual = system.sample()
    cpp.motion_12.assert_called_once()
    assert cpp.motion_12.call_args.args[1].shape == (12, 17)
    for name in ("Mesh", "Plane"):
        assert expected[name + "_ft"] > 0.
        for key in ("_fx", "_fy", "_fz", "_ft"):
            assert_allclose(actual[name + key],
                            expected[name + key], atol=1e-9)


def test_sensor_receives_each_common_point_with_force_on_a(module):
    system = model(1, reverse=True)
    cpp = SimpleNamespace(**vars(module))
    system.bind_cpp(cpp)
    expected, actual = [], []
    reference = evaluate(system, on_force=lambda *item: expected.append(item))
    check(evaluate(system, cpp, on_force=lambda *item: actual.append(item)), reference)
    assert len(actual) == len(expected) == 4
    for (name, *pair_a), (key, *pair_b) in zip(actual, expected, strict=True):
        assert name == key
        assert_allclose(pair_a, pair_b, atol=1e-10, rtol=1e-12)


def test_shared_module_keeps_each_models_parameters_and_positive_gaps(module):
    systems = [model(0, k=300.), model(1, k=1e4), model(2, z=.9)]
    expected = [evaluate(system) for system in systems]
    assert expected[-1][1]["ContactForce1_gap"] > 0
    for system in systems:
        system.bind_cpp(SimpleNamespace(**vars(module)))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = pool.map(lambda system: evaluate(
            system, system.cpp), systems * 2)
        for result, reference in zip(results, expected * 2, strict=True):
            check(result, reference)


def test_coincident_spheres_preserve_the_contact_name_in_the_error(module):
    system = model(2, "sphere")
    system.bind_cpp(SimpleNamespace(**vars(module)))
    a, b, _ = system.contacts[0].pairs[0]
    poses = system.motions(system.state.y)
    poses[b.node] = poses[a.node]
    with pytest.raises(ValueError, match="ContactForce1"):
        contact.evaluate_contacts(system.contacts, poses, np.zeros(
            system.n), None, {}, cpp=system.cpp)


def test_native_contact_validates_jacobians_and_in_place_rhs(module):
    system = model(0)
    system.bind_cpp(SimpleNamespace(**vars(module)))
    poses = system.motions(system.state.y)
    args = system.contacts, poses, np.zeros(system.n)
    for rhs in (np.zeros(system.n)[::-1], np.zeros(system.n - 1), np.zeros(system.n, dtype=int)):
        with pytest.raises(ValueError, match="RHS"):
            contact.evaluate_contacts(*args, rhs, cpp=system.cpp)
    body = system.contacts[0].pairs[0][0]
    poses[body.node].linear = poses[body.node].linear[:, :-1]
    with pytest.raises(ValueError, match="frame shape"):
        contact.evaluate_contacts(*args, None, {}, cpp=system.cpp)


@pytest.mark.parametrize("scenario", [
    dict(shape=0), dict(shape=1), dict(shape=2, reverse=True),
    dict(shape=2, mode=2, size=(1., .6, 1.2)),
    dict(initial=dict(x=.1, z=2.)), dict(initial=dict(z=-.9)),
    dict(partner="v 0 0 -0.1\nv 0 0 0.1\nv 0 1 0\nf 1 2 3\n", initial=dict(z=-.1)),
    dict(mode=2, shape=0, initial=dict(
        z=-.02, qw=math.cos(.1), qx=math.sin(.1), vx=.1)),
])
def test_native_triangle_search_matches_normal_mode(module, tmp_path, monkeypatch, scenario):
    from src.python_modelica.simulations import mesh_contact
    from tests.simulations.test_surface_contact import surface_model

    expected = evaluate(surface_model(tmp_path, **scenario))
    # Building the native tree and all candidate tests must be independent
    # of the reference implementation, including observations and sensors.
    for method in ("Bvh", "convex_triangle", "_ellipsoid"):
        monkeypatch.setattr(mesh_contact, method, Mock(
            side_effect=AssertionError(method)))
    system = surface_model(tmp_path, **scenario)
    system.sample(names_only=True)
    cpp = SimpleNamespace(**vars(module))
    system.bind_cpp(cpp)
    check(evaluate(system, cpp), expected)
    check(evaluate(system, cpp, on_force=Mock()), expected)


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("height,count", [(-.1, 2), (.2, 0), (-.95, 0)])
def test_batched_sphere_on_moving_road(module, tmp_path, monkeypatch, reverse, height, count):
    from src.python_modelica.simulations import mesh_contact
    from tests.simulations.test_surface_contact import surface_model

    # A V-shaped road has two distinct support normals. The seam between
    # them and the diagonals within each side must not add extra springs.
    trough = ("v -2 1 2\nv 0 0 2\nv 2 1 2\nv -2 1 -2\nv 0 0 -2\nv 2 1 -2\n"
              "f 1 2 5\nf 1 4 5\nf 2 3 6\nf 2 5 6\n")
    system = surface_model(tmp_path, obj=trough, reverse=reverse,
                           initial=dict(x=-.5, y=-.5, z=height, wz=1.3, vx=.2),
                           ground=dict(qw=math.cos(.04), qy=math.sin(.04), wz=.5, vy=-.4))
    reference, actual = [], []
    expected = evaluate(system, on_force=lambda *row: reference.append(row))
    assert len(reference) == count
    cpp = SimpleNamespace(**vars(module))
    system.bind_cpp(cpp)
    monkeypatch.setattr(mesh_contact, "_patch", Mock(
        side_effect=AssertionError("Python patch")))
    # A block mixing unsupported shapes can also call the native patch separately.
    check(evaluate(system, SimpleNamespace(
        **dict(vars(cpp), contact_batch=None))), expected)
    monkeypatch.setattr(contact, "_evaluate_contacts", Mock(
        side_effect=AssertionError("Python contact")))
    check(evaluate(system, cpp, on_force=lambda *row: actual.append(row)), expected)
    for (name, *pair_a), (key, *pair_b) in zip(actual, reference, strict=True):
        assert name == key
        assert_allclose(pair_a, pair_b, atol=1e-10, rtol=1e-12)


@pytest.mark.parametrize("radius,half,lateral,gap,force", [
    (.43, .0465, 0., -.012, (0., 0., 120.)),       # tread
    (.477, .011, .05625, .014, (0., 0., 0.)),      # flange clear of the rail
    (.477, .011, .04125, -.001, (0., 10., 0.)),    # flange on either side
    (.477, .011, -.04125, -.001, (0., -10., 0.)),
])
def test_disk_on_closed_rail_mesh(module, tmp_path, monkeypatch, radius, half, lateral, gap, force):
    from scipy.spatial.transform import Rotation
    from tests.simulations.test_surface_contact import surface_model

    # The top diagonal passes through x=y=0. A spinning disk crossing it
    # should have one support, with no change of load or normal.
    rail = ("v -2 0 0.03125\nv 2 0 0.03125\nv 2 0 -0.03125\nv -2 0 -0.03125\n"
            "v -2 -0.15 0.03125\nv 2 -0.15 0.03125\nv 2 -0.15 -0.03125\nv -2 -0.15 -0.03125\n"
            "f 1 2 3 4\nf 5 8 7 6\nf 1 5 6 2\nf 2 6 7 3\nf 3 7 8 4\nf 4 8 5 1\n")
    for x, spin in [(-.3, 0.), (0., .08), (.3, 1.23)]:
        rotation = Rotation.from_euler("zx", [spin, math.pi / 2])
        qx, qy, qz, qw = rotation.as_quat()
        px, py, pz = [x, lateral, .418] - \
            rotation.apply([radius, radius, half])
        system = surface_model(tmp_path, obj=rail, mode=2, shape=1, size=(2 * radius, 2 * radius, 2 * half),
                               initial=dict(x=px, y=py, z=pz, qw=qw, qx=qx, qy=qy, qz=qz))
        points = []
        expected = evaluate(system, on_force=lambda _, p, f: points.append(p))
        assert len(points) == int(gap < 0.)
        if lateral == 0.:
            assert_allclose(points[0], [x, 0., gap / 2], atol=1e-10)
        row = expected[1]
        assert_allclose([row["ContactForce1_" + k] for k in ("gap", "fx", "fy", "fz")],
                        [gap, *force], atol=1e-10)
        cpp = SimpleNamespace(**vars(module))
        system.bind_cpp(cpp)
        with monkeypatch.context() as patch:
            patch.setattr(contact, "_evaluate_contacts", Mock(
                side_effect=AssertionError("Python contact")))
            check(evaluate(system, cpp), expected)
