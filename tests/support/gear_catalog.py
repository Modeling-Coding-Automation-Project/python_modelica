"""Expected order, public names, shaft labels and defaults of the gear blocks."""

from math import radians


GEARS = {
    "SimpleGear": ("Gear", "B F"),
    "SimpleGearWithVariableEfficiency": ("VariableEffGear", "B F"),
    "WormGear": ("WormGear", "W G"),
    "CycloidalDrive": ("Cycloidal", "B F R"),
    "HarmonicDrive": ("Harmonic", "B F C"),
    "PlanetaryGear": ("Planetary", "C R S"),
    "CompoundPlanetaryGear": ("Compound", "C R S"),
    "DoublePinionPlanetaryGear": ("DoublePinion", "C R S"),
    "RavigneauxGear": ("Ravigneaux", "C R SL SS"),
    "Differential": ("Diff", "D S1 S2"),
    "LimitedSlipDifferential": ("LSD", "D S1 S2"),
}


def gear_defaults():
    lookup = dict(interpolation=0, extrapolation=0)
    load = dict(interpolation=0, extrapolation=1, velocityThreshold=.01,
                torqueTable=[1, 5, 10], efficiencyTable=[.85, .95, .85])
    simple = dict(ratio=2, reverse=1)
    planetary = dict(ratio=2, efficiency=.96 * .98)
    differential = dict(ratio=4, reverse=0, efficiency=.85 * .92)
    defaults = {
        "SimpleGear": dict(simple, **load, efficiency=.8, backlash=0, gap=1e-6, baseRadius=.1,
                           stiffness=1e6, damping=1e3),
        "SimpleGearWithVariableEfficiency": dict(simple, efficiency=1, minEfficiency=.01),
        "WormGear": dict(ratio=25, reverse=0, efficiency=.74, backEfficiency=.65, frictionModel=0,
                         pressureAngle=radians(17.5), leadAngle=radians(20), friction=.08),
        "CycloidalDrive": dict(teeth=20, ringTeeth=24, efficiency=.9, backEfficiency=.05),
        "HarmonicDrive": dict(load, teeth=100, ringTeeth=102, efficiency=.95),
        "PlanetaryGear": planetary,
        "CompoundPlanetaryGear": dict(planetary, planetRatio=1),
        "DoublePinionPlanetaryGear": dict(ratio=2, planetRatio=1, efficiency=.98 * .98 * .99, JPlanet=0),
        "RavigneauxGear": dict(largeRatio=2, smallRatio=3, efficiency=.98 * .98, smallEfficiency=.98 * .99 * .98),
        "Differential": differential,
        "LimitedSlipDifferential": dict(differential, **lookup, surfaces=4, radius=.13, preloadForce=300,
                                        staticFriction=.35, frictionModel=0, friction=.3, speedTable=[0, 100, 1000],
                                        frictionTable=[.3, .22, .19], wTol=.001, initialLocked=0),
    }
    for kind, params in defaults.items():
        params["powerThreshold"] = .001
        if kind != "SimpleGearWithVariableEfficiency":
            params["losses"] = 0
        for pin in GEARS[kind][1].split():
            params["mu" + pin] = params["J" + pin] = 0
    return defaults


# Mixed driveline blocks have a translational flange at the last pin.
LINEAR_DRIVES = {
    "Leadscrew": ("Screw", "S N"),
    "RackAndPinion": ("Rack", "P R"),
    "Synchronizer": ("Sync", "R H S"),
    "MagicFormulaTire": ("Tire", "A H"),
    "FialaTire": ("FialaTire", "A H"),
    "BrushTire": ("BrushTire", "A H"),
    "HelicalGear": ("Helical", "B F P"),
    "ForceActuatedFrictionClutch": ("ForceClutch", "B F P"),
}


def drive_defaults():
    common = dict(reverse=0, interpolation=0, extrapolation=0)
    efficiency = dict(common, losses=0, powerThreshold=.001,
                      temperature=300, temperatureTable=[280, 300, 320])
    return {
        "Leadscrew": dict(efficiency, lead=.015, frictionModel=0, leadAngle=radians(15), halfAngle=radians(14.5),
                          friction=.08, efficiency=.75, backEfficiency=.45, muS=0,
                          efficiencyTable=[.75, .7, .65], backEfficiencyTable=[.5, .45, .4]),
        "RackAndPinion": dict(efficiency, parameterization=0, radius=.1, teeth=20, pitch=.005,
                              efficiency=.8, muP=0, muR=0, efficiencyTable=[.95, .9, .85]),
        "Synchronizer": dict(common, outerDiameter=.15, innerDiameter=.1, coneAngle=radians(12),
                             frictionModel=0, friction=.3, staticFriction=.35, speedTable=[0, 100, 1000],
                             temperature=300, temperatureTable=[280, 300, 320], frictionTemperatureTable=[.34, .3, .25],
                             staticFrictionTable=[.4, .38, .36], maxTorqueTable=[1000, 1050, 1000],
                             frictionTable=[.3, .22, .19], wTol=.001, thresholdForce=1, dogModel=0, maxTorque=1000,
                             teeth=6, backlash=radians(10), dogStiffness=1e5, dogDamping=100, peakForce=500,
                             notchWidth=.003, detentDamping=.1, detentFriction=.01, frictionSpeed=.05,
                             coneGap=.003, dogGap=.005, overlap=.003, toothHeight=.01, rearStop=1,
                             stopStiffness=1e6, stopDamping=1e3, shiftDamping=100, engagementSpeed=radians(30)),
        "MagicFormulaTire": dict(radius=.3, normalLoad=3000, B=10, C=1.9, D=1, E=.97, vLow=1,
                                 slipMin=-1.5, slipMax=1.5, rollingResistance=0, J=1, initialSpeed=0),
        **{kind: dict(radius=.3, normalLoad=3000, Cx=60000, muStatic=1, muSliding=.85, relaxationX=0, vLow=1,
                      slipMin=-1.5, slipMax=1.5, rollingResistance=0, J=1, initialSpeed=0)
           for kind in ("FialaTire", "BrushTire")},
        "HelicalGear": dict(ratio=2, reverse=1, pitchRadius=.04, helixAngle=radians(30)),
        "ForceActuatedFrictionClutch": dict(surfaces=4, radius=.05, friction=.15, staticFriction=.18,
                                            wTol=.001, initialLocked=0),
    }
