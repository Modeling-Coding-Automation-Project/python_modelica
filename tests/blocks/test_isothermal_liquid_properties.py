"""Reference properties and pressure laws for Isothermal Liquid."""

import warnings

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.isothermal_liquid_properties import fluid_options, get_fluid


def test_water_reference_and_default_entrained_air():
    water = get_fluid({"fluid": "Water"})
    props = water.preview(101325)
    assert props["reference_density"] == 998.21
    assert props["reference_bulk_modulus"] == 2.1791e9
    assert props["kinematic_viscosity"] == 1.0034e-6
    assert_allclose(props["density"], .995 * 998.21 + .005 * 1.225)
    assert_allclose(props["bulk_modulus"], 1 /
                    (.995 / 2.1791e9 + .005 / 101325))
    assert_allclose(props["viscosity"], props["density"] * 1.0034e-6)


@pytest.mark.parametrize("option", fluid_options(), ids=lambda o: o["id"])
def test_editor_defaults_match_simulation(option):
    fluid = get_fluid({"fluid": option["id"]})
    assert fluid == get_fluid({"fluid": option["id"], **option["defaults"]})
    props = fluid.preview(2e6)
    assert_allclose(props["density"], fluid.density(2e6 - 101325))
    assert_allclose(props["bulk_modulus"], fluid.bulk_modulus(2e6 - 101325))
    assert props["viscosity"] > 0


@pytest.mark.parametrize("config, rho, nu", [
    (dict(fluid="WaterTemperature"), 998.20715, 1.003395e-6),
    (dict(fluid="EthyleneGlycol", concentration=.3, basis="volume"),
     1045.25258, .0021564351 / 1045.25258),
    (dict(fluid="JetA", temperature=233.15), 843.866667, 9.2e-6),
    (dict(fluid="HydraulicOil", temperature=313.15), 844.067234, 41.342847e-6),
])
def test_pure_reference_values_at_fixed_temperature(config, rho, nu):
    props = get_fluid(dict(config, air_fraction=0)).preview(101325)
    assert_allclose([props["density"], props["kinematic_viscosity"]], [
                    rho, nu], rtol=1e-6)
    if config["fluid"] == "HydraulicOil":
        assert_allclose(props["bulk_modulus"], 1.367206776e9)


@pytest.mark.parametrize("gain", [0, 6])
def test_custom_air_free_pressure_law(gain):
    fluid = get_fluid(dict(fluid="Custom", density=830, bulk_modulus=1.5e9,
                           kinematic_viscosity=42e-6, air_fraction=0,
                           bulk_model="linear" if gain else "constant", atmospheric_pressure=90000))
    gauge = np.array([-30000., 0., 3e6, 15e6])
    ratio = (1 + gain * gauge / 1.5e9)**(1 /
                                         gain) if gain else np.exp(gauge / 1.5e9)
    assert_allclose(fluid.density(gauge), 830 * ratio)
    assert_allclose(fluid.bulk_modulus(gauge), 1.5e9 + gain * gauge)
    assert_allclose(fluid.preview(60000)["viscosity"], 830 * ratio[0] * 42e-6)


def test_air_dissolution_preserves_mass_and_effective_modulus():
    options = dict(fluid="Water", air_fraction=.02, bulk_model="linear", polytropic_index=1.4,
                   atmospheric_pressure=100000, critical_pressure=3.1e6)
    liquid = get_fluid(options)
    dissolved = get_fluid(dict(options, dissolution=True))
    gauge = np.array([-50000., 0., 100000., 1.5e6, 3e6, 3.2e6])
    density = dissolved.density(gauge)
    bulk = dissolved.bulk_modulus(gauge)
    assert_allclose(density[:2], liquid.density(gauge[:2]))
    assert_allclose(bulk[:2], liquid.bulk_modulus(gauge[:2]))
    assert np.all(density[2:] > liquid.density(gauge[2:]))
    assert_allclose(bulk[-2:], 2.1791e9 + 6 * gauge[-2:])
    # At the midpoint, half of the initial gas remains free. The other
    # half retains its mass but contributes no separate volume.
    volume = .98 / (1 + 6 * 1.5e6 / 2.1791e9)**(1 /
                                                6) + .01 * (1 / 16)**(1 / 1.4)
    assert_allclose(density[3] * volume, .98 * 998.21 + .02 * 1.225)
    derivative = (dissolved.density(gauge + 1) -
                  dissolved.density(gauge - 1)) / 2
    assert_allclose(bulk, density / derivative, rtol=1e-5)


def test_pressure_policy_checks_actual_state_and_limits_trial_pressure():
    options = dict(fluid="Water", minimum_pressure=10000,
                   atmospheric_pressure=100000)
    fluid = get_fluid(options)
    assert fluid.density(-1e6) == fluid.density(-90000)
    assert fluid.bulk_modulus(-1e6) == fluid.bulk_modulus(-90000)
    with pytest.raises(ValueError, match="10000"):
        fluid.check_pressure(np.array([0., -90001.]))
    with pytest.raises(ValueError, match="10000"):
        fluid.preview(5000)
    with pytest.warns(RuntimeWarning, match="10000"):
        get_fluid(dict(options, pressure_check="warning")
                  ).check_pressure(-90001)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        get_fluid(dict(options, pressure_check="none")).check_pressure(-90001)


@pytest.mark.parametrize("config", [
    None, {}, {"fluid": []}, {"fluid": "unknown"}, {
        "fluid": "Water", "density": 770},
    {"fluid": "Water", "temperature": 300}, {
        "fluid": "Water", "unknown": True},
    {"fluid": "Custom", "density": 0}, {
        "fluid": "Custom", "bulk_modulus": float("nan")},
    {"fluid": "HydraulicOil", "temperature": 0}, {
        "fluid": "HydraulicOil", "temperature": 500},
    {"fluid": "Seawater", "concentration": .2}, {
        "fluid": "EthyleneGlycol", "basis": "invalid"},
    {"fluid": "Seawater", "concentration": None}, {
        "fluid": "EthyleneGlycol", "basis": []},
    {"fluid": "Water", "pressure_check": ""}, {
        "fluid": "Water", "minimum_pressure": 2e5},
    {"fluid": "Water", "air_fraction": -1}, {"fluid": "Water", "air_fraction": 1.1},
    {"fluid": "Water", "dissolution": 1}, {
        "fluid": "Water", "polytropic_index": False},
    {"fluid": "Water", "dissolution": True, "critical_pressure": 100000},
    {"fluid": "Water", "dissolution": True, "air_fraction": 1},
    {"fluid": "Water", "bulk_model": "invalid"},
    {"fluid": "Water", "bulk_model": "linear", "bulk_gain": 30000},
])
def test_invalid_fluid_settings(config):
    with pytest.raises(ValueError):
        get_fluid(config)


def test_preview_rejects_unrepresentable_properties():
    for config, pressure in [
        (dict(fluid="Water", air_fraction=0), 1e308),
        (dict(fluid="Water", polytropic_index=.00001), 1),
        (dict(fluid="Water", dissolution=True), 1e308),
        (dict(fluid="HydraulicOil", atmospheric_pressure=1e30), 1e30),
        (dict(fluid="Custom", density=10**250, kinematic_viscosity=10**250), 101325),
        (dict(fluid="Water"), float("inf")),
        (dict(fluid="Water"), None),
    ]:
        with pytest.raises(ValueError):
            get_fluid(config).preview(pressure)
