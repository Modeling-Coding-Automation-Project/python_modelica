"""Check native integration of flexible sections and tire relaxation states."""

import shutil

import numpy as np
import pytest

from src.python_modelica.simulations.cpp import MatrixProgram
from src.python_modelica.simulations.multibody import MultibodySystem
from .test_multibody import part


def test_fixed_steps_project_beam_and_tire_loads(tmp_path):
    pytest.importorskip("pybind11")
    if not shutil.which("cmake"):
        pytest.skip("CMake is required to compile the C++ kernels")

    # Both models have three free frames. Reuse the binary even though the
    # tire model has extra first-order states between positions and speeds.
    beam = [part("Fixed", 0), part("FlexibleBeam", 1, elements=3),
            part("WorldForce", 1, fx=4.)]
    tires = [part("Fixed", 0), part("MagicFormulaTire3D", 1),
             part("FialaTire3D", 2, relaxationX=.25),
             part("BrushTire3D", 3, relaxationX=.4, relaxationY=.2)]
    for i in range(1, 4):
        tires.append(part("Body", i, name=f"Hub{i}", m=20.,
                          initial=dict(x=i, z=.29, vx=5., vy=.3, wy=20., qx=.02)))
    for parts in (beam, tires):
        for method in ("euler", "rk4"):
            reference = MultibodySystem(parts, 9.80665)
            system = MultibodySystem(parts, 9.80665)
            MatrixProgram(tmp_path, [], {}, {}).compile(system, None)
            for _ in range(10):
                reference.step(.00025, method, {})
                system.step(.00025, method, {})
                np.testing.assert_allclose(
                    system.state.y, reference.state.y, atol=1e-11, rtol=1e-10)
            assert system._fixed_step.steps == 10
            signals = system.sample()
            if system.beams:
                assert signals["FlexibleBeam_energy"] > 0
            for tire in system.tires:
                assert signals[tire.name + "_fz"] > 0
                for index in (tire.slip_state, tire.angle_state):
                    if index is not None:
                        assert abs(system.state.y[index]) > 1e-5


def test_live_wing_setting_and_intake_flow_in_coupled_stages(tmp_path):
    from src.python_modelica.projects import ProjectStore
    from src.python_modelica.simulations.runner import _load_simulator, record
    from .test_intake_drag import _intake

    pytest.importorskip("pybind11")
    if not shutil.which("cmake"):
        pytest.skip("CMake is required to compile the C++ kernels")
    data = _intake("FixedWingForce1", wires=[
        ("Body1.frame_a", "IntakeDrag1.frame_b"),
        ("Body1.frame_a", "FixedWingForce1.frame_b"),
    ])
    data["blocks"][4]["initial"] = dict(vx=6., vz=-.2, wy=.5)
    data["blocks"][5]["controller"] = {"write": ["incidence"]}
    data["controller_code"] = "FixedWingForce1_incidence = .02 + time*.1"
    data["settings"].update(solver="rk4", controller_time_step=.01)
    store = ProjectStore(tmp_path)
    store.create("", "reference", data)
    expected = record(_load_simulator(tmp_path / "reference"))
    data["settings"]["simulation_mode"] = "cpp"
    store.create("", "compiled", data)
    sim = _load_simulator(tmp_path / "compiled")
    actual = record(sim)
    assert sim._mechanism._fixed_step.stages == sim.step_count * 4
    for name, values in expected.variables.items():
        np.testing.assert_allclose(
            actual.variables[name], values, atol=1e-11, rtol=1e-10, err_msg=name)
