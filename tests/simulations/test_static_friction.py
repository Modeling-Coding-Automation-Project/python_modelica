"""Static and sliding tangential reactions of a box on a horizontal plane."""

from math import exp, hypot, tanh

from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.physical import physical_parts
from src.python_modelica.simulations.multibody import MultibodySystem
from tests.support.circuits import circuit


def box_on_floor(*, load=(0., 0.), velocity=(0., 0., 0.), spin=0., gravity=10., reverse=False, **parameters):
    a, b = ("frame_b", "frame_a") if reverse else ("frame_a", "frame_b")
    diagram = circuit("Body1", "Fixed1", "ContactForce1", "FixedTranslation1", "WorldForce1", wires=[
        ("Body1.frame_a", "ContactForce1." + a),
        ("Fixed1.frame_b", "ContactForce1." + b),
        ("Body1.frame_a", "FixedTranslation1.frame_a"),
        ("FixedTranslation1.frame_b", "WorldForce1.frame_b"),
    ])
    box, _, contact, offset, force = diagram["blocks"]
    contact["parameters"].update(
        k=10000., mu=.3, v_small=.01, mu_static=.5, v_static=.001)
    contact["parameters"].update(parameters)
    # The four corners support the 1 kg box. Apply the load at the centre
    # of the common contact patch so equilibrium needs no tipping moment.
    penetration = gravity / (4 * contact["parameters"]["k"])
    box["initial"] = dict(z=-penetration, vx=velocity[0],
                          vy=velocity[1], vz=velocity[2], wz=spin)
    offset["parameters"].update(
        offset_x=.5, offset_y=.5, offset_z=penetration / 2)
    force["parameters"].update(fx=load[0], fy=load[1])
    parts, _ = physical_parts(diagram)
    return MultibodySystem(parts, gravity=gravity)


@pytest.mark.parametrize("reverse", [False, True])
def test_four_contacts_support_diagonal_load_without_creep(reverse):
    model = box_on_floor(load=(1.2, -1.6), reverse=reverse)
    for _ in range(25):
        model.step(.001, "rk4", {})
    y = model.sample()
    sign = -1 if reverse else 1
    assert_allclose([y["ContactForce1_f" + a] for a in "xyz"],
                    [-1.2 * sign, 1.6 * sign, 10 * sign], atol=1e-8)
    assert_allclose(y["ContactForce1_ft"], 2., atol=1e-8)
    assert_allclose([y["Body1_" + k] for k in ("x", "y", "vx",
                    "vy", "wx", "wy", "wz")], 0., atol=1e-9)


@pytest.mark.parametrize("mu_static,normal", [(.5, 10.), (.8, 10.), (.5, 16.), (.2, 6.)])
@pytest.mark.parametrize("ratio", [.5, 1., 1.2])
def test_static_friction_limit_applies_to_resultant_not_each_axis(mu_static, normal, ratio):
    # Even at 120% demand each component alone is below the friction limit.
    limit = mu_static * normal
    demand = ratio * limit
    model = box_on_floor(load=(.6 * demand, -.8 * demand),
                         gravity=normal, mu_static=mu_static)
    y = model.sample()
    reaction = min(demand, limit)
    assert_allclose([y["ContactForce1_" + k] for k in ("fn", "ft", "fx", "fy")],
                    [normal, reaction, -.6 * reaction, .8 * reaction], atol=1e-8)
    model.step(.001, "euler", {})
    y = model.sample()
    if ratio > 1.:
        assert y["Body1_vx"] > 0 and y["Body1_vy"] < 0
    else:
        assert_allclose([y["Body1_vx"], y["Body1_vy"]], 0., atol=1e-10)


@pytest.mark.parametrize("speed", [.0005, .001])
def test_static_reaction_opposes_slip_up_to_threshold(speed):
    # The much faster normal motion does not enter the tangential threshold.
    model = box_on_floor(velocity=(speed, 0., .02), mu=0.)
    y = model.sample()
    assert -5. - 1e-9 <= y["ContactForce1_fx"] < 0
    assert_allclose(y["ContactForce1_fy"], 0., atol=1e-9)


@pytest.mark.parametrize("options", [
    {"v_static": 0.},
    {"v_static": .01, "mu_static": 0.},
])
@pytest.mark.parametrize("speed", [.001, .1])
def test_disabled_mode_keeps_regularized_friction(options, speed):
    vx, vy = .6 * speed, -.8 * speed
    system = box_on_floor(velocity=(vx, vy, 0.), **options)
    assert not system.static_friction
    y = system.sample()
    factor = -.3 * 10 / hypot(vx, vy, .01)
    assert_allclose([y["ContactForce1_f" + c] for c in "xyt"],
                    [factor * vx, factor * vy, -factor * speed])


@pytest.mark.parametrize("speed", [0., .0005, .001, .01, .1, 1.])
@pytest.mark.parametrize("stribeck,viscous", [(.125, .2), (.125, 0.), (0., .2)])
def test_zero_static_coefficient_keeps_independent_sliding_terms(speed, stribeck, viscous, monkeypatch):
    from src.python_modelica.simulations import multibody

    def unexpected_solve(*args):
        pytest.fail("Static friction solver should be bypassed")

    monkeypatch.setattr(multibody, "StaticFriction", unexpected_solve)
    system = box_on_floor(velocity=(speed, 0., 0.), load=(1., 0.), mu_static=0.,
                          mu_stribeck=stribeck, viscous=viscous)
    assert not system.static_friction
    y = system.sample()
    ratio = speed / .1
    dry = 10 * (stribeck * ratio *
                exp((1 - ratio**2) / 2) + .3 * tanh(10 * ratio))
    total = dry + 4 * viscous * speed
    assert_allclose(
        [y["ContactForce1_fx"], y["ContactForce1_ft"]], [-total, total])
    system.step(.0001, "euler", {})
    if speed == 0.:
        assert system.sample()["Body1_vx"] > 0


def test_static_limit_is_independent_of_sliding_peak():
    options = dict(mu_static=.6, mu_stribeck=.1)
    assert_allclose(box_on_floor(load=(9., 0.), **
                    options).sample()["ContactForce1_ft"], 6.)
    y = box_on_floor(velocity=(.1, 0., 0.), **options).sample()
    assert_allclose(y["ContactForce1_ft"], 10 * (.1 + .3 * tanh(10)))


@pytest.mark.parametrize("speed", [.001, .1, 1.])
def test_sliding_combines_stribeck_coulomb_and_viscous_friction(speed):
    # At 1 mm/s each component is below the threshold, but their norm exceeds it.
    y = box_on_floor(velocity=(.6 * speed, -.8 * speed, 0.),
                     v_static=.0009, viscous=.2).sample()
    ratio = speed / .1  # v_brk = 10 v_small
    dry = 10 * (.2 * ratio * exp((1 - ratio**2) / 2) + .3 * tanh(10 * ratio))
    total = dry + 4 * .2 * speed  # Viscosity acts at each of the four corners.
    assert_allclose([y["ContactForce1_f" + c]
                    for c in "xyt"], [-.6 * total, .8 * total, total])


def test_box_slides_under_overload_then_stops_and_holds():
    model = box_on_floor(load=(7., 0.), v_static=.003, viscous=.1)
    for _ in range(20):
        model.step(.001, "rk4", {})
    assert model.sample()["Body1_vx"] > .003
    # A smaller persistent force still has to be balanced once the box stops.
    for _ in range(300):
        model.step(.001, "rk4", {"WorldForce1_fx": 1.})
    y = model.sample()
    assert_allclose(y["Body1_vx"], 0., atol=1e-9)
    assert_allclose(y["ContactForce1_fx"], -1., atol=1e-7)


def test_separation_releases_static_reaction():
    model = box_on_floor(load=(2., 0.))
    assert_allclose(model.sample()["ContactForce1_fx"], -2., atol=1e-8)
    for _ in range(8):
        model.step(.001, "rk4", {"WorldForce1_fz": 50.})
    y = model.sample()
    assert y["ContactForce1_gap"] > 0
    assert y["ContactForce1_fn"] == y["ContactForce1_ft"] == 0.
    assert y["Body1_vx"] > 0
