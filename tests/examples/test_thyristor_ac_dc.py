"""Phase control of a single-phase bridge and smoothing by its LC filter."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from tests import ROOT


def test_thyristor_bridge_firing_angle_and_filtered_voltage(tmp_path):
    diagram = json.loads(
        (ROOT / "src/python_modelica/examples/thyristor_ac_dc.json").read_bytes())
    store = ProjectStore(tmp_path)
    project = store.create("", "bridge", diagram)
    store.run(project["path"], project["revision"])
    with np.load(tmp_path / "bridge/result.npz", allow_pickle=False) as result:
        v = dict(result)
    assert_allclose(v["time"], np.linspace(0, 0.12, 12001))
    # Fire diagonal pairs for 1 ms. At 50 Hz, 18° and 72° correspond
    # to delays of 1 ms and 4 ms from the start of each half cycle.
    ticks = np.arange(len(v["time"]))
    delay = np.where(ticks < 6000, 100, 400)
    for pair, offset in [((1, 3), 0), ((2, 4), 1000)]:
        pulse = (ticks % 2000 - offset - delay) % 2000 < 100
        for j in pair:
            assert_allclose(v[f"Gate{j}_I"], 0.01 * pulse)
            assert_allclose(v[f"Th{j}_iGK"], 0.01 * pulse, atol=1e-12)
            # Conduction continues for several ms after the pulse ends.
            assert np.all(v[f"Th{j}_i"][ticks % 2000 == offset + 750] > 1)

    assert_allclose(v["Rdc_v"], v["L1_v"] + v["R1_v"], atol=1e-10)
    assert_allclose(v["Th1_i"] + v["Th2_i"] + v["Df_i"],
                    v["Rdc_i"] + v["L1_i"], atol=1e-10)
    assert_allclose(v["L1_i"], v["C1_i"] + v["R1_i"], atol=1e-10)
    assert_allclose(np.minimum(v["Df_i"], v["Rdc_v"]), 0, atol=1e-10)

    # Compare a full mains cycle after each transient. The freewheel
    # diode clamps the bridge while the inductor supplies the load.
    for window, angle in [(slice(4000, 6000), 18), (slice(10000, 12000), 72)]:
        ideal = 48 * (1 + np.cos(np.deg2rad(angle))) / np.pi
        assert_allclose(v["R1_v"][window].mean(), ideal, atol=0.3)
        assert np.ptp(v["R1_v"][window]) < 0.2 * np.ptp(v["Rdc_v"][window])
        assert v["Df_i"][window].max() > 1
