"""Catalog validation and curve behavior for mixed rotational/translational drives."""

import math

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.blocks.linear_drives import make_cone_lookup, make_lookup
from tests.support.circuits import circuit


@pytest.mark.parametrize("name,changes", [
    ("Screw1", dict(lead=0)), ("Screw1", dict(reverse=2)
                               ), ("Screw1", dict(leadAngle=math.pi / 2)),
    ("Screw1", dict(halfAngle=-.01)), ("Screw1", dict(halfAngle=math.pi / 2)),
    ("Screw1", dict(frictionModel=2)), ("Screw1", dict(powerThreshold=0)),
    ("Screw1", dict(losses=1, leadAngle=math.radians(80), halfAngle=0, friction=.2)),
    ("Screw1", dict(efficiency=0)), ("Screw1", dict(
        backEfficiency=0)), ("Screw1", dict(muS=-.1)),
    ("Screw1", dict(temperatureTable=[0, 100, 200])), ("Screw1", dict(
        backEfficiencyTable=[.8, 1, 1.1])),
    ("Screw1", dict(backEfficiencyTable=[.8, 1])), ("Screw1", dict(
        temperatureTable=[200, 300, 300])),
    ("Rack1", dict(parameterization=2)), ("Rack1",
                                          dict(radius=0)), ("Rack1", dict(teeth=2.5)),
    ("Rack1", dict(temperature=0)), ("Rack1",
                                     dict(pitch=0)), ("Rack1", dict(losses=3)),
    ("Rack1", dict(temperatureTable=300)), ("Rack1", dict(
        muR=-1)), ("Rack1", dict(efficiencyTable=[1, 0, .7])),
    ("Rack1", dict(temperatureTable=[290, 330],
     efficiencyTable=[.9, .8], interpolation=1)),
    ("Sync1", dict(innerDiameter=.15)), ("Sync1", dict(coneAngle=math.pi / 2)),
    ("Sync1", dict(speedTable=[-1, 0, 1])), ("Sync1",
                                             dict(frictionTable=[.1, np.nan, .3])),
    ("Sync1", dict(staticFriction=.3)), ("Sync1", dict(
        frictionModel=1, frictionTable=[.35, .2, .1])),
    ("Sync1", dict(frictionModel=3)), ("Sync1", dict(temperature=0)),
    ("Sync1", dict(temperatureTable=[280, 300, 300])), ("Sync1", dict(
        temperatureTable=[0, 300, 320])),
    ("Sync1", dict(frictionTemperatureTable=[.3, 0, .2])), ("Sync1", dict(
        staticFrictionTable=[.35, .3, .2])),
    ("Sync1", dict(frictionModel=2, staticFrictionTable=[.34, .38, .36])),
    ("Sync1", dict(maxTorqueTable=[1000, 0, 1000])
     ), ("Sync1", dict(maxTorqueTable=[1000, 1200])),
    ("Sync1", dict(dogModel=2)), ("Sync1", dict(
        wTol=0)), ("Sync1", dict(peakForce=-1)),
    ("Sync1", dict(teeth=4, backlash=math.pi / 2)), ("Sync1", dict(dogStiffness=0)),
    ("Sync1", dict(coneGap=.005)), ("Sync1", dict(
        overlap=.01)), ("Sync1", dict(rearStop=2)),
    ("Sync1", dict(extrapolation=3)), ("Sync1", dict(interpolation=.5)),
    ("Helical1", dict(ratio=0)), ("Helical1", dict(
        reverse=2)), ("Helical1", dict(pitchRadius=0)),
    ("Helical1", dict(helixAngle=-math.pi / 2)
     ), ("Helical1", dict(helixAngle=math.pi / 2)),
    ("ForceClutch1", dict(surfaces=1.5)), ("ForceClutch1", dict(radius=0)),
    ("ForceClutch1", dict(friction=0)), ("ForceClutch1", dict(staticFriction=.15)),
    ("ForceClutch1", dict(wTol=0)), ("ForceClutch1", dict(initialLocked=2)),
])
def test_invalid_linear_drive_parameters(name, changes):
    data = circuit(name)
    data["blocks"][0]["parameters"].update(changes)
    with pytest.raises(ValueError, match=name):
        validate_diagram(data)


def test_forward_and_reverse_efficiency_curves_and_signed_slip():
    data = circuit("Screw1", "Rack1", "Sync1")
    screw, rack, sync = [block["parameters"] for block in data["blocks"]]
    screw.update(halfAngle=0, losses=2, interpolation=1)
    rack.update(losses=2, extrapolation=1)
    sync.update(frictionModel=1, friction=.5, speedTable=[
                0, 1, 2], frictionTable=[.3, .2, .1])
    validate_diagram(data)
    table = make_lookup([("Screw1", screw), ("Rack1", rack), ("Sync1", sync)])
    assert_allclose(table(0, np.array([290, 300, 310])), [.725, .7, .675])
    assert_allclose(
        table(0, np.array([290, 300, 310]), back=True), [.475, .45, .425])
    assert table(0, 100) == 1 and 0 < table(0, 900) < .01
    assert_allclose(
        table(1, np.array([250, 290, 350]), back=True), [.95, .925, .85])
    assert_allclose(table(2, np.array([-1.5, 0, 1.5, 10])), [.15, .3, .15, 0])


def test_thread_geometry_allows_self_locking_and_only_limits_active_forward_efficiency():
    data = circuit("Screw1")
    params = data["blocks"][0]["parameters"]
    params.update(losses=1, halfAngle=0, friction=.2, leadAngle=math.atan(.1))
    validate_diagram(data)
    params.update(frictionModel=1, leadAngle=math.radians(80))
    validate_diagram(data)


def test_error_extrapolation_reports_block_and_applies_to_both_directions():
    data = circuit("Screw1")
    params = data["blocks"][0]["parameters"]
    params.update(losses=2, extrapolation=2)
    validate_diagram(data)
    lookup = make_lookup([("Screw1", params)])
    for back in (True, False):
        with pytest.raises(ValueError, match="Screw1"):
            lookup(0, 350, back)


def test_synchronizer_temperature_interpolation_uses_pointwise_static_limit():
    data = circuit("Sync1")
    p = data["blocks"][0]["parameters"]
    p.update(frictionModel=2, interpolation=1, extrapolation=1, speedTable=[0, 10], frictionTable=[.3, .2],
             frictionTemperatureTable=[.4, .3, .2], staticFrictionTable=[.45, .35, .25])
    validate_diagram(data)
    lookup = make_cone_lookup([("Sync1", p)])
    assert_allclose(lookup(0, 310), (.25, .30, 1037.5))
    assert_allclose(lookup(0, 350), (.2, .25, 1000))
    # The inactive two-point speed table can coexist with a smooth temperature table.
    p.update(frictionModel=1)
    with pytest.raises(ValueError, match="Sync1"):
        validate_diagram(data)


def test_synchronizer_temperature_extrapolation_preserves_friction_order_and_positive_torque():
    data = circuit("Sync1")
    p = data["blocks"][0]["parameters"]
    p.update(frictionModel=2, temperatureTable=[290, 310], frictionTemperatureTable=[.2, .3],
             staticFrictionTable=[.5, .4], maxTorqueTable=[500, 400])
    validate_diagram(data)
    lookup = make_cone_lookup(
        [("Sync1", p), ("Sync2", dict(p, extrapolation=2))])
    kinetic, static, torque = lookup(0, np.array([100, 300, 330, 400]))
    assert_allclose([kinetic[1], static[1], torque[1]], [.25, .45, 450])
    assert np.all((0 < kinetic) & (kinetic <= static) & (torque > 0))
    assert kinetic[2] == pytest.approx(.3)
    with pytest.raises(ValueError, match="Sync2"):
        lookup(1, 320)
