"""Structural Jacobians for free sections, mechanical interfaces and contacts."""

import numpy as np
import pytest

from src.python_modelica.app import _load_example
from src.python_modelica.blocks.multibody import INTERFACES, interface_joint
from src.python_modelica.blocks.physical import physical_parts
from src.python_modelica.simulations.interfaces import CoupledMotion
from src.python_modelica.simulations.motion_sparsity import motion_dependencies
from src.python_modelica.simulations.multibody import MultibodySystem
from src.python_modelica.simulations.spatial import _rotation
from tests.simulations.test_multibody import part


def _spatial(name):
    parts, _ = physical_parts(_load_example(name))
    return [interface_joint(p) if p["type"] in INTERFACES else p for p in parts
            if p["domain"] == "multibody" or p["type"] in INTERFACES]


def _check_rates(system, rows, y):
    baseline = system.rates(y, {})
    for j, delta in enumerate(1e-6 * np.eye(len(y))):
        affected = np.flatnonzero(~np.isclose(system.rates(
            y + delta, {}), baseline, atol=1e-10, rtol=1e-12))
        for i in affected:
            assert j in rows[i], (i, j)


def test_beam_transfers_loads_only_one_element_per_evaluation():
    system = MultibodySystem([part("FlexibleBeam", 1, elements=5),
                              part("Spherical", 2, parent=1), part("Body", 2, r_CM_x=.3)], 9.81)
    state = system.state
    rows = motion_dependencies(system)
    nodes = system.beams[0].nodes
    q, u = state.bases[nodes[2]]
    assert rows[q.start] == {state.split + u.start}
    # Four quaternion components and three angular speeds.
    assert len(rows[q.start + 3]) == 7
    assert len(rows[state.split + u.start]) == 3 * 13
    assert state.bases[nodes[4]][0].start not in rows[state.split + u.start]
    _check_rates(system, rows, state.y +
                 np.random.default_rng(1).normal(0., .03, state.y.size))


def test_constraints_couple_tree_branches_but_leave_floating_body_independent():
    system = MultibodySystem(
        [*_spatial("four_bar"), part("Body", 1000, name="Independent")], 9.81)
    rows = motion_dependencies(system)
    coordinates = {j.coordinates.start for j in system.order if j.qkeys}
    rates = {system.state.split +
             j.speeds.start for j in system.order if j.ukeys}
    assert system.cuts and len(rates) == 3
    for i in rates:
        assert rows[i] == coordinates | rates


def test_gas_only_coupling_applies_flow_to_its_moving_mount():
    system = MultibodySystem([part("Body", 1), part("IntakeDrag", 2, parent=1),
                              part("Body", 3, name="Free")], 0.)
    coupling = CoupledMotion(system, [])
    rows = motion_dependencies(system, coupling, 2)
    assert len(rows) == 2 + len(system.state.y)
    for node, mounted in ((1, True), (3, False)):
        speed = system.state.split + system.state.bases[node][1].start
        assert ({0, 1} <= rows[2 + speed]) == mounted


def test_shared_shaft_transfers_loads_between_two_independent_beam_bases():
    system = MultibodySystem([
        part("Fixed", 0),
        part("Revolute", 1, name="A") | {
            "interface": "RotationalMultibodyInterface"},
        part("Revolute", 2, name="B") | {
            "interface": "RotationalMultibodyInterface"},
        part("FlexibleBeam", 3, parent=1, name="Left", elements=2),
        part("FlexibleBeam", 4, parent=2, name="Right", elements=2),
    ], 0.)
    coupling = CoupledMotion(system, ["A", "B"])
    rows = motion_dependencies(system, coupling, 3)
    assert len(rows) == len(system.state.y) - 4 + 3
    kept = np.flatnonzero(coupling.keep).tolist()
    for beam in system.beams:
        _, mid, tip = beam.nodes
        q, u = system.state.bases[mid]
        mid_x = 3 + kept.index(q.start)
        tip_x = 3 + kept.index(system.state.bases[tip][0].start)
        assert all(mid_x in row and tip_x not in row for row in rows[:3])
        assert {0, 1, 2} <= rows[3 + kept.index(system.state.split + u.start)]


def test_elevator_contact_columns_follow_the_reduced_and_separate_state_orders():
    system = MultibodySystem(_spatial("elevator"), 9.81)
    coupling = CoupledMotion(system, ["Axle"])
    for separate in (False, True):
        coupling.separate = separate
        gates = []
        rows = motion_dependencies(system, coupling, 2, gates=gates)
        assert rows == motion_dependencies(system, coupling, 2)
        assert len(rows) == len(system.state.y)
        assert sum(map(len, rows)) < .1 * len(rows)**2
        y = system.state.y if separate else np.r_[
            0., 0., system.state.y[coupling.keep]]
        axle = (system.state.split + coupling.u[0],) if separate else (0, 1)
        assert len(gates) == 2 * (len(system.beams[0].nodes) - 2)
        near = set()
        for x, center, radius, indices, cols in gates:
            assert x in cols
            for i in indices:
                assert set(cols) <= rows[i]
            if np.linalg.norm(y[x:x + 3] - center) <= radius:
                near.add(indices)
        assert axle in near and len(near) == 2


@pytest.mark.parametrize("reverse", [False, True])
def test_pivot_bound_keeps_direct_beam_loads_and_moving_contact(reverse):
    # The first free section always loads the shaft through the beam. Other
    # sections can only affect the shaft rate directly through rim contacts.
    pivot = part("Revolute", 0 if reverse else 1,
                 parent=1 if reverse else 0, offset_x=.4)
    system = MultibodySystem([
        part("Fixed", 0), pivot, part("FlexibleBeam",
                                      2, parent=1, elements=4, radius=.03),
        part("FixedTranslation", 3, parent=1,
             offset_x=-.17, offset_y=-.2, offset_z=-.1),
        part("Body", 3, shape=1, lengthX=.4, lengthY=.4, lengthZ=.2),
        part("ContactForce", 3, parent=2),
    ], 0.)
    gates = []
    rows = motion_dependencies(system, gates=gates)
    joint = next(j for j in system.order if j.kind == "Revolute")
    assert joint.reverse == reverse
    shaft = system.state.split + joint.speeds.start
    _, first, second, *_ = system.beams[0].nodes
    q1, q2 = (system.state.bases[node][0].start for node in (first, second))
    assert q1 in rows[shaft] and all(q1 not in cols for *_, cols in gates)
    assert any(q2 in cols for *_, cols in gates)
    y = system.state.y.copy()
    y[joint.coordinates] = 2.5
    y[shaft] = .03
    pose = system.motions(y)[3]
    y[q2:q2 + 3] = pose.position + _rotation(pose.quaternion) @ [-.029, .2, .1]
    active = [row.copy() for row in rows]
    for x, center, radius, indices, cols in gates:
        if np.linalg.norm(y[x:x + 3] - center) > radius + 1e-5:
            for i in indices:
                active[i].difference_update(cols)
    assert q2 in active[shaft] and len(active[shaft]) < len(rows[shaft])
    _check_rates(system, active, y)
