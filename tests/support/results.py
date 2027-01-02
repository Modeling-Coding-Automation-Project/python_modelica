"""Create a project with known waveforms for the editor and viewer APIs."""

import json

import numpy as np

from tests.support.circuits import circuit


def project(folder, **changes):
    folder.mkdir(parents=True)
    diagram = {
        **circuit(),
        "blocks": [
            {"id": "r", "name": "load_R", "type": "Resistor", "parameters": {"R": 2},
             "x": 0, "y": 0, "rotation": 0},
            {"id": "g", "name": "GND1", "type": "Ground", "parameters": {},
             "x": 50, "y": 0, "rotation": 0},
        ],
    }
    (folder / "diagram.json").write_text(json.dumps(diagram))
    arrays = dict(time=[0, 0.5], load_R_v=[2, -1], load_R_i=np.array([1, -0.5], dtype=">f4"),
                  GND1_v=[0, 0], GND1_i=[0, 0], u0=[2, -1], other_v=[1, 1]) | changes
    np.savez_compressed(folder / "result.npz", **
                        {k: v for k, v in arrays.items() if v is not None})
    return folder
