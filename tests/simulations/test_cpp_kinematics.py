"""Batched C++ frame traversal, including closed loops and floating bases."""

from concurrent.futures import ThreadPoolExecutor
import json
import shutil

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica import ProjectStore
from src.python_modelica.simulations.kinematics import joint_tree
from src.python_modelica.simulations.multibody import MultibodySystem
from src.python_modelica.simulations.runner import _load_simulator, record
from tests import ROOT
from .test_multibody import part


@pytest.fixture(scope="module")
def compiled(tmp_path_factory):
    pytest.importorskip("pybind11")
    if not shutil.which("cmake"):
        pytest.skip("CMake is required to compile the C++ kernels")
    folder = tmp_path_factory.mktemp("mechanisms")
    diagram = json.loads((ROOT / "src/python_modelica/examples/four_bar.json").read_bytes())
    diagram["settings"].update(end_time=.06, simulation_mode="cpp")
    ProjectStore(folder).create("", "linkage", diagram)
    return folder, _load_simulator(folder / "linkage")


def test_four_bar_and_second_project_keep_independent_traversals(compiled):
    folder, first = compiled
    store = ProjectStore(folder)
    diagram = json.loads((folder / "linkage/diagram.json").read_bytes())
    diagram["settings"]["simulation_mode"] = "normal"
    store.create("", "normal", diagram)
    reference = record(_load_simulator(folder / "normal"))

    # Same compiled structure, separate extension and different mount heights.
    diagram["settings"]["simulation_mode"] = "cpp"
    for block in diagram["blocks"]:
        if block["type"] == "FixedTranslation":
            block["parameters"]["offset_z"] += .5
    store.create("", "raised", diagram)
    shutil.copytree(folder / "linkage/build", folder / "raised/build")
    second = _load_simulator(folder / "raised")
    assert first._cpp.module.JointTree is not second._cpp.module.JointTree
    for sim, height in [(first, 0), (second, .5)]:
        assert sim._mechanism._tree_motions is not None
        result = record(sim)
        assert_allclose(result.time, reference.time)
        for key, values in reference.variables.items():
            delta = height if key.startswith("Body") and key.endswith("_z") else 0
            assert_allclose(result.variables[key], values + delta, rtol=1e-9, atol=1e-11, err_msg=key)


def _tree(system, module):
    return joint_tree(system.frames, system.roots, system.order, system.state.bases,
                      system.identity, cpp=module)


@pytest.mark.parametrize("free_body", [False, True])
def test_dynamic_width_strided_states_and_independent_results(compiled, free_body):
    parts = [part("Body", 0, name="Base")]
    if not free_body:
        parts.extend([
            part("Prismatic", 1, name="Slide", nx=1, ny=2, offset_x=.5),
            part("Revolute", 1, parent=2, ny=2, nz=-1, offset_y=.3),
            part("FixedRotation", 2, parent=3, angle=.7, ny=1, offset_z=.4),
            part("FixedTranslation", 4, parent=3, offset_z=-.6), part("Body", 4, name="Tip"),
            part("Prismatic", 1, parent=5, name="Branch", ny=-1), part("Body", 5, name="Side"),
            part("Fixed", 6), part("Body", 7, name="Free"),
        ])
    system = MultibodySystem(parts, 0)
    native = _tree(system, compiled[1]._cpp.module)
    system._tree_motions = None  # Compare to individual Joint.follow operations.
    states = np.random.default_rng(9).normal(size=(len(system.state.y), 8)).T
    with ThreadPoolExecutor(max_workers=2) as pool:
        snapshots = list(pool.map(native, states))
    for y, snapshot in zip(states, snapshots, strict=True):
        for node, expected in system.motions(y).items():
            for key, value in vars(expected).items():
                assert_allclose(getattr(snapshot[node], key), value, atol=1e-14, rtol=1e-14)


@pytest.mark.parametrize("kind", ["Cylindrical", "Universal", "Planar", "Spherical"])
def test_multi_axis_joints_keep_general_traversal(compiled, kind):
    system = MultibodySystem([part("Fixed", 0), part(kind, 1), part("Body", 1)], 0)
    assert _tree(system, compiled[1]._cpp.module) is None


def test_tree_rejects_bad_indices_and_shapes_and_owns_geometry(compiled):
    build = compiled[1]._cpp.module.JointTree
    rates = np.array([-1])
    links = np.array([[0, 2, 0, 0, 1]])
    offset, fixed, axis = np.ones((1, 3)), np.zeros((1, 4)), np.array([[0., 0., 1.]])
    tree = build(rates, links, offset, fixed, axis)
    offset[:] = 0
    links[0, 0] = 1  # Parent cannot be the child itself.
    with pytest.raises(ValueError):
        build(rates, links, offset, fixed, axis)
    links[0, 0] = 0
    with pytest.raises(ValueError):
        build(rates, links, offset, fixed[:, :3], axis)
    with pytest.raises(ValueError):
        build(np.array([2]), links, offset, fixed, axis)
    fixed[0, 0] = 1
    with pytest.raises(ValueError):
        tree(np.zeros(1), offset, fixed)
    with pytest.raises(ValueError):
        tree(np.zeros(2), offset.ravel(), fixed)
    assert_allclose(tree(np.zeros(2), offset, fixed)[1, :3], 1)
