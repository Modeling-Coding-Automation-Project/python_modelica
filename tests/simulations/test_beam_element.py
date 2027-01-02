"""Objectivity and work balance of the discrete Cosserat rod."""

import numpy as np
from numpy.testing import assert_allclose
import pytest
from scipy.spatial.transform import Rotation

from src.python_modelica.simulations.beam_element import BeamElement


def beam(**parameters):
    defaults = dict(length=1., elements=1, GA1=70., GA2=90., EA=400., EI1=2., EI2=3., GJ=4.,
                    kappa1=0., kappa2=0., kappa3=0., damping=0., tensionOnly=0)
    return BeamElement(defaults | parameters)


def test_extension_shear_and_force_couple():
    p = np.array([[0., 0., 0.], [.2, -.1, 1.05]])
    q = Rotation.identity(2).as_quat(scalar_first=True)
    forces, torques, energy = beam().evaluate(p, q, p * 0, p * 0)
    force = np.array([14., -9., 20.])
    assert_allclose(forces, [force, -force])
    assert_allclose(torques, [.5 * np.cross(p[1], force)] * 2)
    assert energy == pytest.approx(.5 * force @ [.2, -.1, .05])


@pytest.mark.parametrize("axis,stiffness", [(0, 2.), (1, 3.), (2, 4.)])
def test_pure_bend_or_twist_near_half_turn(axis, stiffness):
    angle = np.pi - 1e-7
    log = np.eye(3)[axis] * angle
    rotations = Rotation.from_rotvec([np.zeros(3), log])
    chord = Rotation.from_rotvec(.5 * log).apply([0., 0., 1.])
    p = np.array([np.zeros(3), chord])
    q = rotations.as_quat(scalar_first=True)
    q[1] *= -1
    f, t, energy = beam().evaluate(p, q, p * 0, p * 0)
    assert_allclose(f, 0., atol=1e-12)
    assert_allclose(t, [stiffness * log, -stiffness * log], atol=1e-12)
    assert energy == pytest.approx(.5 * stiffness * angle**2)


def test_ten_turns_of_twist_distributed_over_forty_elements():
    # Each relative log stays on its principal branch despite coincident
    # end orientations. Arbitrary quaternion sign changes must have no effect.
    p = np.zeros((41, 3))
    p[:, 2] = np.linspace(0., 1., 41)
    twist = 20 * np.pi
    q = Rotation.from_rotvec(twist * p).as_quat(scalar_first=True)
    q[::3] *= -1
    f, t, energy = beam(elements=40).evaluate(p, q, p * 0, p * 0)
    assert_allclose(f, 0., atol=1e-11)
    assert_allclose(t[1:-1], 0., atol=1e-11)
    assert_allclose(t[[0, -1], 2], [4 * twist, -4 * twist])
    assert energy == pytest.approx(.5 * 4 * twist**2)


def test_natural_curve_is_stress_free_even_in_rigid_motion():
    count = 16
    kappa = np.array([4., -6., 8.])
    base = Rotation.from_rotvec([-.7, 2., -.9])
    steps = np.arange(count + 1)[:, None]
    rotations = base * Rotation.from_rotvec(steps * kappa / count)
    midpoints = base * Rotation.from_rotvec((steps[:-1] + .5) * kappa / count)
    chords = midpoints.apply([0., 0., 1. / count])
    p = np.vstack(([0., 0., 0.], chords.cumsum(axis=0))) + [2., 3., 4.]
    q = rotations.as_quat(scalar_first=True)
    q[::2] *= -1
    omega = np.broadcast_to([1., -2., 3.], p.shape)
    v = np.cross(omega, p) + [.25, 3., -2.]
    rod = beam(elements=count,
               kappa1=kappa[0], kappa2=kappa[1], kappa3=kappa[2], damping=.3)
    f, t, energy = rod.evaluate(p, q, v, omega)
    assert_allclose(f, 0., atol=2e-11)
    assert_allclose(t, 0., atol=2e-11)
    assert energy < 1e-22


@pytest.mark.parametrize("damping", [0., .3])
def test_finite_rotation_virtual_work_and_kelvin_voigt_dissipation(damping):
    # Independently differentiate both strains by perturbing world positions
    # and rotating the directors about arbitrary world axes.
    rng = np.random.default_rng(372)
    rotations = Rotation.from_rotvec(rng.normal(size=(4, 3)))
    p = rng.uniform(-.3, .3, size=(4, 3))
    v, omega = rng.normal(size=(2, 4, 3))
    rod = beam(elements=3, kappa1=.5, kappa2=-.25, kappa3=.8, damping=damping)
    h = 1 / 3

    def strains(dt):
        r = Rotation.from_rotvec(dt * omega) * rotations
        log = (r[:-1].inv() * r[1:]).as_rotvec()
        midpoint = r[:-1] * Rotation.from_rotvec(.5 * log)
        chord = np.diff(p + dt * v, axis=0)
        extension = midpoint.inv().apply(chord) / h - [0., 0., 1.]
        return np.column_stack((extension, log / h - [.5, -.25, .8]))

    dt = 1e-6
    strain = strains(0.)
    rate = (strains(dt) - strains(-dt)) / (2 * dt)
    stiffness = np.array([70., 90., 400., 2., 3., 4.])
    f, t, energy = rod.evaluate(
        p, rotations.as_quat(scalar_first=True), v, omega)
    assert energy == pytest.approx(.5 * h * np.sum(stiffness * strain**2))
    power = np.sum(f * v + t * omega)
    assert power == pytest.approx(-h * np.sum(stiffness *
                                  rate * (strain + damping * rate)), rel=1e-8)
    assert_allclose(f.sum(axis=0), 0., atol=1e-12)
    assert_allclose((t + np.cross(p, f)).sum(axis=0), 0., atol=1e-12)


@pytest.mark.parametrize("length,speed,tension,energy", [
    (.9, 2., 0., 0.),        # Slack even while the ends move apart.
    (1.1, -2., 0., 2.),      # Rapid unloading cannot push on the ends.
    (1.1, 1., 80., 2.),
])
def test_axial_tension_only(length, speed, tension, energy):
    p = np.array([[0., 0., 0.], [0., 0., length]])
    v = np.array([[0., 0., 0.], [0., 0., speed]])
    q = Rotation.identity(2).as_quat(scalar_first=True)
    f, _, stored = beam(tensionOnly=1, damping=.1).evaluate(p, q, v, p * 0)
    assert_allclose(f[:, 2], [tension, -tension])
    assert stored == pytest.approx(energy)
