"""Compare generated beam dynamics, contact and playback columns across backends."""

import shutil

import numpy as np
import pytest

from src.python_modelica.projects import ProjectStore
from tests.support.circuits import circuit

pytest.importorskip("pybind11")
pytestmark = pytest.mark.skipif(
    not shutil.which("cmake"), reason="CMake is optional")


def test_cpp_beam_bends_and_lifts_off_plane(tmp_path):
    # Point local +Z downwards. The tip initially compresses the floor by 1 mm.
    data = circuit("Fixed1", "FixedTranslation1", "FixedRotation1", "FlexibleBeam1",
                   "WorldForce1", "ContactForce1", "Fixed2", wires=[
                       ("Fixed1.frame_b", "FixedTranslation1.frame_a"),
                       ("FixedTranslation1.frame_b", "FixedRotation1.frame_a"),
                       ("FixedRotation1.frame_b", "FlexibleBeam1.frame_a"),
                       ("FlexibleBeam1.frame_b", "WorldForce1.frame_b"),
                       ("FlexibleBeam1.frame_b", "ContactForce1.frame_a"),
                       ("ContactForce1.frame_b", "Fixed2.frame_b"),
                   ])
    data["blocks"][1]["parameters"]["offset_z"] = 1.029
    data["blocks"][2]["parameters"].update(ny=1, nz=0, angle=np.pi)
    data["blocks"][3]["parameters"].update(elements=3, length=1., radius=.03)
    data["blocks"][4]["parameters"]["fx"] = 4.
    data["blocks"][5]["parameters"]["k"] = 1e4
    data["settings"].update(time_step=.0005, end_time=.015, gravity=0.)
    store = ProjectStore(tmp_path)

    def simulate(mode):
        data["settings"]["simulation_mode"] = mode
        project = store.create("", mode, data)
        store.run(mode, project["revision"])
        with np.load(tmp_path / mode / "result.npz", allow_pickle=False) as archive:
            return dict(archive)

    expected = simulate("normal")
    actual = simulate("cpp")
    assert (tmp_path / "cpp/gen_code/main.cpp").is_file()
    assert actual["ContactForce1_fn"][0] == pytest.approx(10.)
    assert actual["ContactForce1_fn"][-1] == 0.
    assert actual["FlexibleBeam1.node3_x"][-1] > .001
    assert actual["FlexibleBeam1_energy"][-1] > 0.
    assert actual.keys() == expected.keys()
    for key, values in expected.items():
        np.testing.assert_allclose(
            actual[key], values, rtol=1e-9, atol=1e-10, err_msg=key)
