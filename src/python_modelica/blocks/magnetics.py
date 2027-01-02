"""Nonlinear core parameterizations shared by the inductor and transformer."""

from ..i18n import tr
from ..validation import check_number

MODELS = ("NonlinearInductor", "NonlinearTransformer")
VECTORS = ("currentTable", "fluxTable", "fieldTable", "densityTable")
INTERNAL = {"flux": "Wb", "iMag": "A"}


def core_parameters(*, transformer=False):
    """Single saturation point, measured flux-current or B-H data, in SI units."""
    return (
        ("coreMode", "", 0, "coreMode"),
        ("L", "H", .04 if transformer else .0002, "positive"),
        ("Lsat", "H", .01 if transformer else .0001, "positive"),
        ("fluxSat", "Wb", .00016 if transformer else .000013, "positive"),
        ("currentTable", "A", [0, .4, .8, 1.2, 1.6, 2] if transformer else
         [0, .64, 1.28, 1.92, 2.56, 3.2], "coreTable"),
        ("fluxTable", "Wb", [0, .000161, .00025, .000284, .000295, .000299] if transformer else
         [0, .0000129, .00002, .0000227, .0000236, .0000239], "coreTable"),
        ("coreLength", "m", .2 if transformer else .032, "positive"),
        ("coreArea", "m²", .0002 if transformer else .000016, "positive"),
        ("fieldTable", "A/m", [0, 200, 400, 600, 800, 1000], "coreTable"),
        ("densityTable", "T", [0, .81, 1.25, 1.42, 1.48, 1.49], "coreTable"),
    )


def check_inductances(name, linear, saturated):
    if saturated > linear:
        raise ValueError(tr("server.coreInductances", name=name))


def validate(name, params):
    check_inductances(name, params["L"], params["Lsat"])
    for x, y in (VECTORS[:2], VECTORS[2:]):
        error = tr("server.coreTable", name=name, x=x, y=y)
        for key in (x, y):
            vector = params[key]
            if not isinstance(vector, (tuple, list)) or len(vector) < 2:
                raise ValueError(error)
            for value in vector:
                check_number(
                    value, tr("server.parameter", name=name, field=key))
            # Both columns must be strictly monotone to invert the curve at each stage.
            if any(a >= b for a, b in zip(vector, vector[1:])):
                raise ValueError(error)
        u, v = params[x], params[y]
        if len(u) != len(v) or not (u[0] == v[0] == 0 or
                                    (u[0] < 0 < u[-1] and v[0] < 0 < v[-1])):
            raise ValueError(error)
