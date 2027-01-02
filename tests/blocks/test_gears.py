"""Gear geometry and table checks shared between editor saves and simulation."""

import math

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.blocks.gears import make_lookup
from tests.support.circuits import circuit


@pytest.mark.parametrize("name,changes", [
    ("Gear1", dict(ratio=0)), ("Gear1", dict(
        efficiency=0)), ("Gear1", dict(losses=3)),
    ("Gear1", dict(velocityThreshold=0)), ("Gear1", dict(interpolation=.5)),
    ("Gear1", dict(backlash=2)), ("Gear1", dict(
        gap=0)), ("Gear1", dict(baseRadius=0)),
    ("Gear1", dict(stiffness=0)), ("Gear1", dict(damping=-1)),
    ("Gear1", dict(torqueTable=[1, 1, 2])
     ), ("Gear1", dict(torqueTable=[-1, 0, 1])),
    ("Gear1", dict(efficiencyTable=[.1, 0, 1])), ("Gear1", dict(
        efficiencyTable=[.1, 1, 1.01])),
    ("Gear1", dict(torqueTable=[1, 2],
     efficiencyTable=[.4, .5], interpolation=1)),
    ("VariableEffGear1", dict(minEfficiency=0)
     ), ("VariableEffGear1", dict(efficiency=math.inf)),
    ("WormGear1", dict(ratio=1)), ("WormGear1", dict(pressureAngle=math.pi / 2)),
    ("WormGear1", dict(leadAngle=math.pi)), ("WormGear1", dict(frictionModel=2)),
    ("Cycloidal1", dict(teeth=1.5)), ("Cycloidal1", dict(backEfficiency=0)),
    ("Harmonic1", dict(ringTeeth=100)
     ), ("Harmonic1", dict(torqueTable=[1, 2])),
    ("Harmonic1", dict(
        efficiencyTable=[.8, np.nan, 1])), ("Planetary1", dict(ratio=1)),
    ("Compound1", dict(planetRatio=0)), ("DoublePinion1", dict(JPlanet=-1)),
    ("Ravigneaux1", dict(largeRatio=1)), ("Ravigneaux1", dict(smallRatio=2)),
    ("Ravigneaux1", dict(smallEfficiency=0)), ("Diff1", dict(muS1=-.1)),
    ("LSD1", dict(friction=.35)), ("LSD1", dict(
        frictionModel=1, staticFriction=.3)),
    ("LSD1", dict(speedTable=0)), ("LSD1", dict(speedTable=[0, True, 2])),
    ("LSD1", dict(frictionTable=[.2, 0, .1])), ("LSD1", dict(extrapolation=2)),
])
def test_invalid_gear_parameters(name, changes):
    data = circuit(name)
    data["blocks"][0]["parameters"].update(changes)
    with pytest.raises(ValueError, match=name):
        validate_diagram(data)


def test_absolute_gear_tables_do_not_insert_an_origin_and_extrapolation_stays_passive():
    data = circuit("Gear1", "Harmonic1", "LSD1")
    gear, harmonic, clutch = [block["parameters"] for block in data["blocks"]]
    gear.update(losses=2, torqueTable=[
                1, 2, 4], efficiencyTable=[.25, .5, 1], interpolation=1, extrapolation=0)
    harmonic.update(losses=2, torqueTable=[1, 2], efficiencyTable=[.6, .7])
    clutch.update(frictionModel=1, speedTable=[
                  0, 1, 2], frictionTable=[.3, .2, .1])
    validate_diagram(data)
    table = make_lookup(
        [("Gear1", gear), ("Harmonic1", harmonic), ("LSD1", clutch)])
    assert_allclose(
        table(0, np.array([-1.5, 1.5, 3, 6])), [.375, .375, .75, 1])
    assert_allclose(table(1, np.array([0, 1.5, 3])), [.6, .65, .7])
    assert_allclose(table(2, np.array([-1, 0, .5, 4])), [.2, .3, .25, 0])
    assert 0 < table(0, 0) < .25


def test_clutch_static_friction_exceeds_only_active_curve_and_limits_extrapolation():
    data = circuit("LSD1")
    p = data["blocks"][0]["parameters"]
    p.update(frictionModel=1, friction=.4, speedTable=[
             1, 2, 3], frictionTable=[.1, .2, .3])
    validate_diagram(data)
    assert make_lookup([("LSD1", p)])(0, 4) == p["staticFriction"]
    p.update(frictionModel=0)
    with pytest.raises(ValueError, match="LSD1"):
        validate_diagram(data)
