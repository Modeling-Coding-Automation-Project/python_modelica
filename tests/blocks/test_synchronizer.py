"""Check contact forces, torques and dissipated power before the shaft balance."""

import math

from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.blocks.synchronizer import make_synchronizer
from tests.support.circuits import circuit


def contact(**parameters):
    data = circuit("Sync1")
    params = data["blocks"][0]["parameters"]
    params.update(parameters)
    validate_diagram(data)
    evaluate = make_synchronizer([("Sync1", "Synchronizer", params)])
    return lambda x, v=0., angle=0., slip=0., response=None: evaluate(0, x, v, angle, slip, response=response)


@pytest.mark.parametrize("sign", [1, -1])
def test_detent_positions_and_cone_capacity(sign):
    evaluate = contact(reverse=int(sign < 0))
    radius = (.15 + .1) / (4 * math.sin(math.radians(12)))
    for mm, load in [(2, 0), (3, 0), (3.75, 250), (4.5, 500), (5.25, 250), (6, 0)]:
        x = mm / 1000
        expected = (sign * load, x, min(x, .003), .3 *
                    radius * load, .35 * radius * load, 0, 0)
        assert_allclose(evaluate(sign * x), expected, atol=1e-12)


def test_wide_detent_releases_before_dog_engagement_and_obeys_force_threshold():
    # Effective width is 5 mm from the cone seat to the start of engagement.
    evaluate = contact(notchWidth=.02, thresholdForce=300, frictionModel=1,
                       speedTable=[0, 10], frictionTable=[.3, .1])
    assert_allclose(evaluate(.00425)[3:5], [0, 0])
    radius = .25 / (4 * math.sin(math.radians(12)))
    for slip in (-5, 5):
        assert_allclose(evaluate(.0055, slip=slip)[3:5], [
                        500 * .2 * radius, 500 * .35 * radius])
    assert_allclose(evaluate(.008)[3:5], [0, 0])


def test_dog_clutch_friction_capacity_tracks_tooth_overlap():
    evaluate = contact()
    for mm, capacity in [(5, 0), (8, 0), (11.5, 500), (15, 1000), (16, 1000)]:
        assert evaluate(mm / 1000)[5] == pytest.approx(capacity)


@pytest.mark.parametrize("sign", [1, -1])
def test_stops_damp_only_compression_and_limit_measured_linkage_travel(sign):
    settings = dict(shiftDamping=0, detentDamping=0,
                    detentFriction=0, reverse=int(sign < 0))
    evaluate = contact(**settings)
    for direction, x, dog, cone, capacity in [(1, .016, .015, .003, 1000), (-1, -.001, 0, 0, 0)]:
        # Each stop deflects 1 mm, giving 1000 N plus 100 N if moving into it.
        for speed, force, power in [(.1, 1100, 10), (-.1, 1000, 0)]:
            result = evaluate(sign * x, sign * direction * speed)
            assert_allclose(
                result, [sign * direction * force, dog, cone, 0, 0, capacity, power])
    free = contact(**settings, rearStop=0)
    assert_allclose(free(-sign * .001, -sign * .1), [0] * 7)


@pytest.mark.parametrize("sign", [1, -1])
def test_massless_shift_velocity_with_detent_friction_and_unilateral_stop(sign):
    evaluate = contact(reverse=int(sign < 0))
    for x, elastic, speed, damping in [(.0045, 500, .02, 100.1), (.016, 1000, .02, 1100.1),
                                       (.016, 1000, -.02, 100.1)]:
        drag = damping * speed + 5 * math.tanh(speed / .05)
        force = elastic + drag
        # Unit response corresponds to imposing the force directly.
        correction = evaluate(sign * x, sign * force, response=1)
        assert sign * force - correction == pytest.approx(sign * speed)
        assert evaluate(sign * x, sign *
                        speed)[-1] == pytest.approx(drag * speed)


def test_massless_undamped_shift_has_no_unique_speed():
    with pytest.raises(ValueError):
        contact(shiftDamping=0)(.001, 10, response=1)


@pytest.mark.parametrize("angle,slip,blocked", [
    (0, .5, False), (0, -.501, True), (0, .501, True),
    (.1, 0, False), (-.101, 0, True), (math.pi / 2, 0, False),
])
def test_dynamic_dog_blocks_entry_above_speed_limit_or_outside_tooth_gap(angle, slip, blocked):
    evaluate = contact(dogModel=1, peakForce=0, teeth=4,
                       backlash=.2, engagementSpeed=.5)
    force, dog, cone, _, _, torque, _ = evaluate(.006, angle=angle, slip=slip)
    # A blocked sleeve compresses the stop 1 mm beyond the initial 5 mm gap.
    assert_allclose([force, dog, cone, torque], [
                    1000 if blocked else 0, .005 if blocked else .006, .003, 0])


@pytest.mark.parametrize("flank", [-1, 1])
def test_dynamic_tooth_torque_is_periodic_and_dissipates_only_on_approach(flank):
    evaluate = contact(dogModel=1, teeth=4, backlash=.2,
                       dogStiffness=1000, dogDamping=10)
    # Use the next space between teeth, a quarter turn from the zero position.
    assert_allclose(evaluate(.012, angle=math.pi / 2 +
                    flank * .09, slip=2)[5:], [0, 0])
    angle = math.pi / 2 + flank * .12
    assert_allclose(evaluate(.012, angle=angle, slip=flank * 2)
                    [5:], [flank * 40, 40])
    assert_allclose(evaluate(.012, angle=angle, slip=-
                    flank * 2)[5:], [flank * 20, 0])
