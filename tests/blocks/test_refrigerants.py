"""Refrigerant tables and pressure recovery without a CoolProp installation."""

from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.blocks.refrigerants import fluid_options, get_fluid
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit


# CoolProp HEOS at 1,234,567 Pa (between table knots), using the source
# fluid definitions. Temperature [K], enthalpies [J/kg], volumes [m³/kg].
REFERENCE = {
    "R134a": (320.57217, 267644.107, 422471.4, .00089752357, .016210009),
    "R32": (286.87302, 224502.11, 516892.632, .00099428111, .029532730),
    "R410A": (287.48447, 222328.988, 424965.525, .00090139982, .020821580),
    "R22": (304.50678, 238361.788, 414570.357, .00085821809, .019012571),
    "R1234yf": (320.92319, 266630.732, 391324.96, .00099993970, .014024386),
    "R1234ze(E)": (331.75892, 282645.067, 419623.149, .00096291007, .014810998),
    "R290": (308.72206, 294460.421, 610501.985, .00210466538, .037031983),
    "R600a": (349.07596, 392957.832, 652710.011, .00209615602, .030739303),
    "R717": (305.06954, 496550.5, 1632777.795, .00168804679, .104550114),
    "R744": (238.90344, 124590.132, 436339.941, .00091460340, .031201722),
}


@pytest.mark.parametrize("name", REFERENCE)
def test_refrigerant_saturation_and_wet_mixture(name):
    fluid = get_fluid(name)
    p = 1_234_567
    sat = fluid.saturation(p)
    assert_allclose(sat, REFERENCE[name], rtol=1e-5)
    bubble, hf, hg, vf, vg = sat
    dew = 287.59527 if name == "R410A" else bubble
    for x in (0, .3, 1):
        t, quality, v = fluid.properties(p, (1 - x) * hf + x * hg)
        assert_allclose(t, (1 - x) * bubble + x * dew, atol=1e-4)
        assert_allclose([quality, v], [x, (1 - x) * vf + x * vg], atol=1e-12)


@pytest.mark.parametrize("h,temperature,quality,volume", [
    (223139.774, 290, 0, .00080615305),
    (450192.442, 345, 1, .01902351023),
])
def test_r134a_single_phase(h, temperature, quality, volume):
    assert_allclose(get_fluid("R134a").properties(1_234_567, h),
                    [temperature, quality, volume], rtol=1e-5)


@pytest.mark.parametrize("option", [f for f in fluid_options() if f["id"] != "Water"],
                         ids=lambda f: f["id"])
def test_two_phase_defaults_bounds_and_rigid_tank_round_trip(option):
    fluid = get_fluid(option["id"])
    bubble = fluid.saturation(fluid.pressure)[0]
    t, x, _ = fluid.properties(fluid.pressure, fluid.h)
    assert_allclose(t, bubble - 5, atol=.002)
    assert x == 0
    p, _, _, x, level, *_ = fluid.receiver_state(1, fluid.U, .01)
    assert_allclose(p, fluid.pressure, atol=5)
    assert 0 < level < 1 and 0 < x < 1
    low, high = option["minPressure"], option["maxPressure"]
    for p in (low - 1, high + 1):
        with pytest.raises(ValueError) as error:
            fluid.properties(p, fluid.h)
        assert option["id"] in str(error.value)
    # Low-pressure liquids are especially sensitive to interpolation noise.
    for p in (low * 1.1345, fluid.pressure, high * .98):
        _, hf, hg, _, _ = fluid.saturation(p)
        for h in (hf - 1000, hf, (hf + hg) / 2, hg, hg + 10000):
            t, x, v = fluid.properties(p, h)
            state = fluid.receiver_state(1, h - p * v, v)
            assert_allclose(state[:4], [p, h, t, x], rtol=1e-6, atol=1e-8)


@pytest.mark.parametrize("value", ["", "R999", "../Water", None, ["R134a"]])
def test_settings_reject_unknown_fluids(value):
    with pytest.raises(ValueError, match="二相流体"):
        SimulationSettings(two_phase_fluid=value)


def test_reservoir_pressure_must_be_valid_for_the_selected_fluid():
    diagram = circuit("TPRes1")
    diagram["settings"]["two_phase_fluid"] = "R744"
    reservoir = diagram["blocks"][0]
    with pytest.raises(ValueError, match="R744"):
        validate_diagram(diagram)
    reservoir["commented"] = True
    validate_diagram(diagram)
    reservoir["commented"] = False
    reservoir["parameters"]["pressure"] = 1e6
    validate_diagram(diagram)


def test_enthalpy_outside_table_and_impossible_tank_state_fail():
    fluid = get_fluid("R134a")
    for h in (0, 1e7):
        with pytest.raises(ValueError, match="R134a"):
            fluid.properties(1e6, h)
    with pytest.raises(ValueError, match="R134a"):
        fluid.receiver_state(1, 2e5, 100)
