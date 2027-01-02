"""Tread laws, transient slips and axle reactions for both tire domains."""

from math import atan, cos, hypot, sin, tan

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.blocks.tire import brush, fiala
from src.python_modelica.simulations import runner
from src.python_modelica.simulations.motion_sparsity import motion_dependencies
from src.python_modelica.simulations.multibody import MultibodySystem
from tests.simulations.test_mechanics import simulate
from tests.simulations.test_multibody import part
from tests.support.circuits import circuit
from tests.support.models import load_model


@pytest.mark.parametrize("law", [fiala, brush])
def test_small_slip_stiffness_and_limits(law):
    def force(slip, tangent, load=4000, mu=1, sliding=.8):
        return law(slip, tangent, load, 60000, 45000, mu, sliding)[:2]

    assert_allclose(force(1e-10, -1e-10), [6e-6, 4.5e-6])
    assert force(.1, .1, load=0) == force(.1, .1, mu=0, sliding=0) == (0., 0.)
    for slip, tangent in ((0, 0), (.03, -.04), (-.2, 4), (1, .3)):
        x, y = force(slip, tangent)
        assert_allclose(force(-slip, -tangent), [-x, -y])
        assert hypot(x, y) <= 4000
        assert slip * x >= 0 and tangent * y <= 0


def test_fiala_critical_slips_and_combined_friction():
    def loads(x, y):
        return fiala(x, y, 3000, 30000, 45000, 1, 1)

    assert_allclose(loads(.05, 0), [1500, 0, 1])
    assert_allclose(loads(.1, 0), [2250, 0, 1])
    assert_allclose(loads(0, .1), [0, -2625, .5])
    assert_allclose(loads(0, .2), [0, -3000, 0])
    x, y, h = fiala(.6, .8, 3000, 30000, 45000, 1, .7)
    assert_allclose([hypot(x, y), h], [2100, 0])


@pytest.mark.parametrize("slip,tangent", [(.008, .01), (-.04, .07), (0., -.6)])
def test_brush_integrates_stick_and_slide_over_the_same_patch(slip, tangent):
    # Sum bristle forces independently, from the leading to the trailing edge.
    z = (np.arange(50000) + .5) / 50000
    elastic = np.array([60000 * slip, -45000 * tangent])[:, None] * 2 * z
    pressure = 6 * 3000 * z * (1 - z)
    magnitude = np.linalg.norm(elastic, axis=0)
    stick = magnitude <= pressure
    elastic[:, ~stick] *= .8 * pressure[~stick] / magnitude[~stick]
    fx, fy, h = brush(slip, tangent, 3000, 60000, 45000, 1., .8)
    assert_allclose([fx, fy], elastic.mean(axis=1), atol=.04)
    assert_allclose(h, stick.mean(), atol=1e-5)


def axle(kind):
    return circuit(kind, "Omega1", "RRef1", "Vel1", "Ref1", wires=[
        (kind + ".A", "Omega1.p"), ("Omega1.n", "RRef1.p"),
        (kind + ".H", "Vel1.p"), ("Vel1.n", "Ref1.p"),
    ])


@pytest.mark.parametrize("kind", ["FialaTire", "BrushTire"])
def test_controller_checks_friction_after_simultaneous_writes(tmp_path, kind):
    data = axle(kind)
    data["blocks"][0]["controller"] = {
        "read": ["fx"], "write": ["muStatic", "muSliding"]}
    data["controller_code"] = f"{kind}_muStatic = .6\n{kind}_muSliding = .5 if time < .001 else .7"
    data["settings"].update(end_time=.005, time_step=.001)
    load_model(tmp_path, data)
    simulator = runner._load_simulator(tmp_path / "project")
    assert getattr(simulator, kind + "_muSliding") == .5
    with pytest.raises(ValueError, match=kind):
        simulator.step()
    assert getattr(simulator, kind + "_muSliding") == .5


@pytest.mark.parametrize("kind", ["FialaTire", "BrushTire"])
@pytest.mark.parametrize("length", [0., .25])
def test_axle_force_and_relaxation(tmp_path, kind, length):
    data = axle(kind)
    tire, shaft, _, hub, _ = data["blocks"]
    tire["parameters"].update(relaxationX=length, muSliding=1)
    shaft["parameters"]["w0"] = 34
    hub["parameters"]["v0"] = 10
    data["settings"].update(end_time=.05, time_step=.0005, solver="rk4")
    t, signals = simulate(tmp_path, data)
    slip = .02 * (1 - np.exp(-10 * t / length)) if length else .02
    force = 60000 * slip
    if kind == "BrushTire":
        force = 3000 * (1 - (1 - force / 9000)**3)
    assert_allclose(signals[kind + "_slip"], .02)
    assert_allclose(signals[kind + "_fx"], force)
    assert_allclose(signals[kind + "_fH"], -force)
    assert_allclose(signals[kind + "_tauA"], .3 * force)
    assert_allclose(signals[kind + "_lossPower"], .2 * force)


@pytest.mark.parametrize("kind,changes", [
    ("FialaTire", dict(muSliding=1.1)), ("BrushTire", dict(Cx=0)),
    ("FialaTire3D", dict(Cy=-1)), ("BrushTire3D", dict(nominalLoad=-1)),
    ("BrushTire3D", dict(muStatic=.5)), ("FialaTire3D", dict(relaxationY=-.1)),
])
def test_inconsistent_tire_parameters(kind, changes):
    data = circuit(kind)
    data["blocks"][0]["parameters"].update(changes)
    with pytest.raises(ValueError, match=kind):
        validate_diagram(data)


@pytest.mark.parametrize("kind", ["FialaTire3D", "BrushTire3D"])
def test_relaxed_tire_transmits_reaction_to_moving_road(kind):
    hub = part("Body", 1, name="Hub", m=100, initial=dict(
        x=1., y=1., z=.48, vx=12., vy=1., wy=40.))
    road = part("Body", 2, name="Road", m=400, lengthX=5, lengthY=5, lengthZ=.2, I_11=800, I_22=800, I_33=1200,
                initial=dict(vx=2.))
    tire = part(kind, 1, parent=2, name="Wheel", relaxationX=.2,
                relaxationY=.5, rollingResistance=0)
    system = MultibodySystem([hub, tire, road], 0.)
    s = system.sample()
    assert_allclose([s["Wheel_slip"], s["Wheel_alpha"],
                    s["Wheel_fx"], s["Wheel_fy"]], [.12, atan(.1), 0, 0])
    # Probing the RHS or sampling must never advance the relaxation states.
    deps = motion_dependencies(system)
    tx, ty = system.tires[0].slip_state, system.tires[0].angle_state
    for node in (1, 2):
        vx = system.state.split + system.state.bases[node][1].start
        assert {tx, ty} <= deps[vx]
        assert vx in deps[tx] and vx in deps[ty]
    system.step(.001, "euler", {})
    s = system.sample()
    x = .12 * 10 * .001 / .2
    y = atan(.1) * 10 * .001 / .5
    law = fiala if kind == "FialaTire3D" else brush
    fx, fy, _ = law(x, tan(y), s["Wheel_fz"], 60000, 45000, 1, .85)
    assert_allclose([s["Wheel_fx"], s["Wheel_fy"]], [fx, fy])
    assert s["Wheel_mz"] > 0
    system.step(.001, "euler", {})
    s = system.sample()
    for axis, initial in zip("xyz", [2000, 100, 0]):
        assert_allclose(100 * s["Hub_v" + axis] + 400 *
                        s["Road_v" + axis], initial, atol=1e-11)


def test_brush_load_scaling_and_fiala_camber():
    def sample(kind, z, angle=0, **parameters):
        body = part("Body", 1, initial=dict(z=z, vx=10., vy=1.,
                    qw=cos(angle / 2), qx=sin(angle / 2)))
        wheel = part(kind, 1, name="T", **parameters)
        return MultibodySystem([body, wheel], 0.).sample()

    a = sample("BrushTire3D", .28, nominalLoad=3000)
    b = sample("BrushTire3D", .29, nominalLoad=3000)
    assert_allclose([a["T_fx"], a["T_fy"]], [2 * b["T_fx"], 2 * b["T_fy"]])
    c = sample("FialaTire3D", .28, .05, camberStiffness=5000, Cx=50, Cy=50)
    d = sample("FialaTire3D", .28, .05, Cx=50, Cy=50)
    assert_allclose(c["T_fy"] - d["T_fy"], -250)
    for kind in ("FialaTire3D", "BrushTire3D"):
        free = sample(kind, .4, .05)
        assert_allclose([free["T_" + k]
                        for k in ("fx", "fy", "fz", "mx", "my", "mz")], 0)
