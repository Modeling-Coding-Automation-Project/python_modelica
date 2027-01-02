"""Signed interface and propeller loads at the mechanism viewer's joint markers."""

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.mechanism import _preview, _scene
from src.python_modelica.mechanism_interfaces import interface_vectors
from tests.simulations.test_propeller_force import drive
from tests.support.circuits import circuit


def _loads(system, **signals):
    def columns(name, fields, *, optional):
        keys = [name + "_" + field for field in fields]
        if optional and any(key not in signals for key in keys):
            return None
        return np.column_stack([signals[key] for key in keys])

    return {(name, kind): (axis, values) for name, kind, axis, values in interface_vectors(system, columns)}


def test_signed_interface_loads_use_normalized_local_axes_and_skip_passive_joints():
    data = circuit("TInterface1", "RInterface1", "Revolute1", "Body1", "Body2", "Body3", "Fixed1", wires=[
        ("TInterface1.frame_b", "Body1.frame_a"), ("Revolute1.frame_b", "Body3.frame_a"),
        # Anchoring B makes the solver traverse the rotary joint in reverse.
        ("RInterface1.frame_a", "Body2.frame_a"), ("RInterface1.frame_b", "Fixed1.frame_b"),
    ])
    data["blocks"][0]["parameters"].update(nx=3, ny=4)
    data["blocks"][1]["parameters"].update(nz=-2)
    system, _ = _preview(_scene("", ""), data, {})
    assert not _loads(system)  # Older pose-only logs.
    loads = _loads(system, TInterface1_f=[-5, 0, 2],
                   RInterface1_tau=[1, -2, 3], Revolute1_tau=[7, 8, 9])
    assert set(loads) == {("TInterface1", "force"), ("RInterface1", "torque")}
    axis, values = loads["TInterface1", "force"]
    assert_allclose(axis, [.6, .8, 0])
    assert_allclose(values, [-5, 0, 2])
    axis, values = loads["RInterface1", "torque"]
    assert_allclose(axis, [0, 0, -1])
    assert_allclose(values, [1, -2, 3])


def test_propeller_hub_shows_signed_thrust_and_drag_opposing_spin():
    data = drive(-2 * np.pi * 50)
    data["blocks"][0]["parameters"]["CT"] = -.15
    system, _ = _preview(_scene("", ""), data, {})
    preview = {kind: values for _, kind, _,
               values in interface_vectors(system)}
    assert_allclose(preview["force"], [-.15 * 1.2 * 50**2 * .25**4])
    assert_allclose(preview["torque"], [.012 * 1.2 * 50**2 * .25**5])
    loads = _loads(system, PropellerForce1_w=[-2, 0, 1], PropellerForce1_tau=[-6, 0, 3],
                   PropellerForce1_T=[-8, 0, -2], PropellerForce1_Q=[4, 0, 1])
    assert_allclose(loads["PropellerForce1", "force"][1], [-8, 0, -2])
    assert_allclose(loads["PropellerForce1", "torque"][1], [4, 0, -1])
