"""Exercise the generated half-bridge, LLC tank and center-tapped rectifier."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from tests import ROOT


def test_llc_resonant_converter(tmp_path):
    diagram = json.loads(
        (ROOT / "src/python_modelica/examples/llc.json").read_bytes())
    store = ProjectStore(tmp_path)
    project = store.create("", "llc", diagram)
    store.run(project["path"], project["revision"])
    with np.load(tmp_path / "llc/result.npz", allow_pickle=False) as result:
        v = dict(result)
    assert_allclose(v["time"], np.linspace(0, 0.0005, 25001))
    assert_allclose(v["Vin_v"], 400)
    assert_allclose(v["Q1_v"] + v["Q2_v"], v["Vin_v"], atol=1e-9)
    assert_allclose(v["Lr_v"] + v["Lm_v"] + v["Cr_v"], v["Q2_v"], atol=1e-9)
    assert_allclose(v["Lr_i"], v["Lm_i"] + v["Rm_i"] + v["Tr1_i1"], atol=1e-9)
    assert_allclose(v["Lm_v"], 4 * v["Tr1_v2"], atol=1e-9)
    assert_allclose(v["Tr1_iCT"], v["D1_i"] + v["D2_i"], atol=1e-9)
    assert_allclose(v["Tr1_iCT"], v["Co_i"] + v["Ro_i"], atol=1e-9)
    assert_allclose(np.minimum(v["D1_i"], v["D2_i"]), 0, atol=1e-9)
    assert not np.any((v["Gate1_V"] > 0) & (v["Gate2_V"] > 0))

    # Last ten periods at 100 kHz. Both MOSFETs turn on at zero voltage
    # after 500 ns of dead time, and the two rectifiers alternate.
    steady = slice(-5001, -1)
    for j in (1, 2):
        gate = v[f"Gate{j}_V"][steady].reshape(10, 500)
        start = (j - 1) * 250
        assert_allclose(gate[:, start:start + 225], 10)
        assert np.all(np.count_nonzero(gate, axis=1) == 225)
        edges = np.flatnonzero(np.diff(v[f"Gate{j}_V"]) > 0)[-10:]
        assert_allclose(v[f"Q{j}_v"][edges], 0, atol=1e-8)
        assert v[f"D{j}_i"][steady].mean() > 1.9
    # Vin/2 at the primary, with an 8:1 turns ratio to each half winding.
    assert_allclose(v["Ro_v"][0], 0, atol=1e-10)
    assert_allclose(v["Ro_v"][steady].mean(), 25, atol=0.3)
    assert np.ptp(v["Ro_v"][steady]) < 1
