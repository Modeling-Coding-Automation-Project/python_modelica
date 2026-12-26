"""SOC- and temperature-dependent properties of a 31 Ah lithium-ion cell."""

from functools import lru_cache

import numpy as np


# Physical calibration from Battery_Pack/battery_pack_model_data.sldd in
# battery-modeling-solutions-with-simscape-and-measured-data (MathWorks).
# Rows at each temperature follow increasing SOC. Columns are open-circuit
# voltage [V], series and polarization resistances [Ω], and time constant [s].
# Compute R1*C1 at the measurement points before interpolation. Values are
# rounded to eight significant digits. No external files are needed at runtime.
_SOC = np.array([0, 0.23361681, 0.3294147, 0.4252126, 0.5210105,
                 0.6168084, 0.7126063, 0.8084042, 0.9042021, 1])
_TEMPERATURE = np.array([278.15, 293.15, 323.15])
_CELL = np.array([
    [  # 278.15 K
        [3.495876, 0.0099999812, 0.0049994777, 9.9158866],
        [3.5585859, 0.0099985643, 0.0049951996, 23.403983],
        [3.6072418, 0.0099873027, 0.0049794232, 49.578998],
        [3.6477124, 0.0099626288, 0.0049811721, 55.634062],
        [3.6931462, 0.0098727544, 0.0045094054, 19.127788],
        [3.7554918, 0.0099954313, 0.0039812797, 19.349756],
        [3.8416542, 0.0099019971, 0.0037669149, 32.257331],
        [3.9510506, 0.0099475314, 0.0041916362, 47.25005],
        [4.0636658, 0.0098886426, 0.0044260402, 17.26002],
        [4.1906518, 0.0099354661, 0.0043148382, 12.674343],
    ],
    [  # 293.15 K
        [3.5132611, 0.0096937511, 0.0017641478, 139.08805],
        [3.5719536, 0.0091123908, 0.0018231996, 84.650576],
        [3.6206833, 0.0089463253, 0.0021560264, 136.59809],
        [3.6576, 0.0087943016, 0.0019006029, 84.458469],
        [3.6976096, 0.0083702809, 0.0017898791, 44.965088],
        [3.7577326, 0.0079665777, 0.0019185478, 29.603508],
        [3.8508349, 0.0082931776, 0.0018800838, 36.788935],
        [3.9577249, 0.008462239, 0.0021443372, 46.601056],
        [4.0670892, 0.0086004634, 0.0015524682, 24.527432],
        [4.1906124, 0.0086943056, 0.0015497078, 65.353231],
    ],
    [  # 323.15 K
        [3.5159291, 0.007081459, 0.0031640356, 3.4854265],
        [3.5723736, 0.0078735893, 0.0022275829, 9.2122321],
        [3.627655, 0.0083717462, 0.0019851573, 25.272238],
        [3.6661129, 0.00835611, 0.0018301981, 22.107818],
        [3.706816, 0.0082078981, 0.0018380377, 18.148733],
        [3.7669665, 0.0078372923, 0.0020743138, 4.7996365],
        [3.8664587, 0.0084318491, 0.0019867238, 17.430713],
        [3.9661736, 0.0085774737, 0.001619022, 18.013996],
        [4.0723632, 0.0078380926, 0.0021103441, 5.3732901],
        [4.1916721, 0.0076103062, 0.0021872775, 3.7639309],
    ],
])


def _interval(grid, x):
    x = np.clip(x, grid[0], grid[-1])
    i = np.searchsorted(grid[1:-1], x)
    fraction = (x - grid[i]) / (grid[i + 1] - grid[i])
    return i, fraction[..., None]


def properties(soc, temperature):
    """Return (Em, R0, R1, tau) for broadcastable charge fractions and kelvins."""
    i, s = _interval(_SOC, soc)
    j, t = _interval(_TEMPERATURE, temperature)
    cold = (1 - s) * _CELL[j, i] + s * _CELL[j, i + 1]
    warm = (1 - s) * _CELL[j + 1, i] + s * _CELL[j + 1, i + 1]
    return tuple(np.moveaxis((1 - t) * cold + t * warm, -1, 0))


# Generated scalar equations query several coefficients at the same state.
_scalar_properties = lru_cache(maxsize=128)(properties)


def coefficient(index, soc, temperature):
    """Select a property by zero-based index for generated equations."""
    if np.isscalar(soc) and np.isscalar(temperature):
        return float(_scalar_properties(soc, temperature)[index])
    return properties(soc, temperature)[index]
