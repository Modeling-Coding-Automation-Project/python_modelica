"""Mechanical diagram boundaries and validation of saved and live parameters."""

from types import SimpleNamespace

import pytest

from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.simulations.controller import ControllerRuntime
from tests.support.circuits import circuit


@pytest.mark.parametrize("name, key, value", [
    ("M1", "m", 0), ("J1", "J", -1),
    ("Spring1", "k", -2), ("RSpring1", "k", 0),
    ("Damp1", "d", -1), ("RDamp1", "d", -1),
    ("Inerter1", "b", 0), ("RInerter1", "b", -1),
    ("Fric1", "Fc", -1), ("RFric1", "tauC", -1),
    ("Fric1", "vSmall", 0), ("RFric1", "wSmall", 0),
    ("Stop1", "k", 0), ("RStop1", "d", -1),
    ("F1", "F", False), ("Torque1", "tau0", float("nan")),
    ("Vel1", "v0", float("inf")), ("Omega1", "w0", None),
    ("Clutch1", "tK", -1), ("Clutch1", "tP", 9), ("Clutch1", "tM", -9),
    ("Clutch1", "tM", 1), ("Clutch1", "wTol", 0), ("Clutch1", "unidirectional", 2),
    ("Clutch1", "initialLocked", -1), ("Converter1", "capacityScale", -1),
])
def test_invalid_mechanical_parameter(name, key, value):
    diagram = circuit(name)
    diagram["blocks"][0]["parameters"][key] = value
    with pytest.raises(ValueError, match=name + ".*" + key):
        validate_diagram(diagram)


def test_clutch_controller_validates_limits_together_before_applying_changes(tmp_path):
    (tmp_path / "controller.py").write_text(
        "class Controller:\n"
        "    def step(self, time):\n"
        "        return 20 + time, 20, -20\n", encoding="utf-8")
    targets = [("FrictionClutch", "Clutch1", key)
               for key in ("tK", "tP", "tM")]
    controller = ControllerRuntime(
        tmp_path, reads=(), targets=targets, period=None)
    controller.set_grid(0, 1, 2)
    sim = SimpleNamespace(time=0, fixed_zeros=(), Clutch1_tK=10, Clutch1_tP=15, Clutch1_tM=-15,
                          Clutch1_unidirectional=0)
    assert controller.apply(sim, 0)
    assert (sim.Clutch1_tK, sim.Clutch1_tP, sim.Clutch1_tM) == (20, 20, -20)
    sim.time = 1
    with pytest.raises(ValueError, match="Clutch1.*tK"):
        controller.apply(sim, 1)
    assert (sim.Clutch1_tK, sim.Clutch1_tP, sim.Clutch1_tM) == (20, 20, -20)


@pytest.mark.parametrize("name", ["Stop1", "RStop1"])
def test_hard_stop_allows_offsets_and_requires_ordered_limits(name):
    diagram = circuit(name)
    limits = diagram["blocks"][0]["parameters"]
    limits.update(lower=-3, upper=-2, d=0)
    assert validate_diagram(diagram) is diagram
    for lower in (-2, 0):
        limits["lower"] = lower
        with pytest.raises(ValueError, match="lower.*upper"):
            validate_diagram(diagram)


@pytest.mark.parametrize("name, signal, invalid", [("M1", "v", "i"), ("J1", "phi", "s")])
def test_mechanical_initials_may_be_partial_and_signed(name, signal, invalid):
    diagram = circuit(name)
    block = diagram["blocks"][0]
    block["initial"] = {signal: -2.5}
    assert validate_diagram(diagram) is diagram
    block["initial"][invalid] = 0
    with pytest.raises(ValueError, match="初期値"):
        validate_diagram(diagram)


@pytest.mark.parametrize("first, second", [
    ("M1", "J1"), ("M1", "Mass1"), ("M1", "R1"), ("J1", "R1"), ("J1", "Mass1"),
])
def test_mechanical_wires_require_matching_domains(first, second):
    diagram = circuit(first, second, wires=[(first + ".p", second + ".p")])
    with pytest.raises(ValueError, match="直接接続"):
        validate_diagram(diagram)


@pytest.mark.parametrize("domain, inside, outside", [
    ("translational", "M1", "F1"), ("rotational", "J1", "Torque1"),
])
def test_mechanical_port_connects_only_matching_flanges(domain, inside, outside):
    child = circuit(inside, wires=[(inside + ".p", "inlet.p")])
    del child["settings"]
    child["connections"][0]["id"] = "inner"
    child["blocks"].append(dict(id="inlet", type="Port", name="P1", x=0, y=0,
                                rotation=0, parameters={}, domain=domain))
    diagram = circuit(outside, "Mass1", wires=[
                      (outside + ".p", "plant.inlet")])
    diagram["blocks"].append(dict(id="plant", type="Subsystem", name="Plant", x=0, y=0,
                                  rotation=0, parameters={}, diagram=child))
    assert validate_diagram(diagram) is diagram
    diagram["connections"][0]["from"]["block"] = "Mass1"
    with pytest.raises(ValueError, match="直接接続"):
        validate_diagram(diagram)


@pytest.mark.parametrize("bounds", [("lower", "upper"), ("lower",)])
def test_controller_checks_both_stop_limits_before_committing_any_command(tmp_path, bounds):
    # Moving both limits past the previous upper bound is valid. Changing
    # just the lower bound to the same value would invert the stop interval.
    (tmp_path / "controller.py").write_text(
        "class Controller:\n"
        "    def step(self, time):\n"
        f"        return (10 + time, 2 + time, 3)[:{1 + len(bounds)}]\n", encoding="utf-8")
    targets = [("ForceSource", "F1", "F")]
    targets.extend(("TranslationalHardStop", "Plant.Stop1", key)
                   for key in bounds)
    controller = ControllerRuntime(
        tmp_path, reads=(), targets=targets, period=None)
    controller.set_grid(0, 1, 2)
    sim = SimpleNamespace(time=0, fixed_zeros=(), F1_F=1,
                          **{"Plant.Stop1_lower": -1, "Plant.Stop1_upper": 1})
    if len(bounds) == 2:
        assert controller.apply(sim, 0)
        assert [getattr(sim, key)
                for key in controller.write_names] == [10, 2, 3]
        sim.time = 1
    previous = vars(sim).copy()
    with pytest.raises(ValueError, match="Plant.Stop1.*lower.*upper"):
        controller.apply(sim, sim.time)
    assert vars(sim) == previous
