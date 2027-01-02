"""Frame ports, SI units and validation for rigid bodies, flexible beams and joints."""

import math
import sys
from typing import NamedTuple

from ..i18n import tr
from . import gas, tire


class Quaternion(NamedTuple):
    """Scalar-first orientation shared by body and spherical joint signals."""

    w: float
    x: float
    y: float
    z: float


RIGID_LINKS = {"FixedTranslation", "FixedRotation", *gas.FRAME_INPUTS}
SHAPES = {0: "box", 1: "cylinder", 2: "sphere", 3: "import"}
QUATERNION = tuple("q" + axis for axis in Quaternion._fields)
POSE = ("x", "y", "z", *QUATERNION)
BODY_UNITS = {
    **dict.fromkeys(POSE[:3], "m"), **dict.fromkeys(QUATERNION, ""),
    **dict.fromkeys(("vx", "vy", "vz"), "m/s"), **dict.fromkeys(("wx", "wy", "wz"), "rad/s"),
}
VARIABLES = {
    "Body": BODY_UNITS,
    "FlexibleBeam": {
        "arcLength": "m", "energy": "J", "fx": "N", "fy": "N", "fz": "N",
        "tx": "N·m", "ty": "N·m", "tz": "N·m",
    },
    "Fixed": {},
    "Prismatic": {"s": "m", "v": "m/s"},
    "Revolute": {"phi": "rad", "w": "rad/s"},
    "Cylindrical": {"s": "m", "v": "m/s", "phi": "rad", "w": "rad/s"},
    "Universal": {"phi1": "rad", "w1": "rad/s", "phi2": "rad", "w2": "rad/s"},
    "Planar": {"s1": "m", "v1": "m/s", "s2": "m", "v2": "m/s", "phi": "rad", "w": "rad/s"},
    "Spherical": {key: unit for key, unit in BODY_UNITS.items() if key.startswith(("q", "w"))},
    "FixedTranslation": {}, "FixedRotation": {},
    "ContactForce": {"gap": "m", "fn": "N", "ft": "N", "fx": "N", "fy": "N", "fz": "N"},
    **dict.fromkeys(tire.SPATIAL, {
        "gap": "m", "slip": "", "alpha": "rad", "camber": "rad",
        "fx": "N", "fy": "N", "fz": "N", "mx": "N·m", "my": "N·m", "mz": "N·m",
        "v": "m/s", "w": "rad/s",
    }),
    "WorldForce": {}, "WorldTorque": {},
    "FixedWingForce": {"speed": "m/s", "alpha": "rad", "lift": "N", "drag": "N", "fx": "N", "fy": "N", "fz": "N"},
}

# Controller inputs held between communication instants.
LOAD_FIELDS = {
    "WorldForce": ("fx", "fy", "fz"), "WorldTorque": ("tx", "ty", "tz"),
    "FixedWingForce": ("incidence",),
}

# Parameter suffixes in generalized speed order. Repeated suffixes share a
# spring and damping coefficient, e.g. the two translations of a planar joint.
JOINT_COEFFICIENTS = {
    "Prismatic": ("",),
    "Revolute": ("",),
    "Cylindrical": ("_s", "_phi"),
    "Universal": ("1", "2"),
    "Planar": ("_s", "_s", "_phi"),
    "Spherical": ("", "", ""),
}

INTERFACES = {
    "TranslationalMultibodyInterface": "Prismatic",
    "RotationalMultibodyInterface": "Revolute",
    "PropellerForce": "Revolute",
}
PROPELLER_MEASUREMENTS = {"D": "m", "T": "N", "Q": "N·m"}


def gas_frame_part(name, kind, parameters, pins):
    """Only the rigid mount belongs to the spatial graph. A and B are gas nodes."""
    return dict(name=name, type=kind, initial={}, parameters=parameters,
                pins={k: pins[k] for k in ("frame_a", "frame_b")})


def interface_joint(part):
    """Spatial side of an ideal, actuated one-axis joint."""
    kind = INTERFACES[part["type"]]
    parameters = dict(part["parameters"], k=0, d=0)
    if part["type"] == "PropellerForce":
        parameters["D"] = part["diameter"]
    return dict(name=part["name"], type=kind, interface=part["type"],
                pins={k: part["pins"][k] for k in ("frame_a", "frame_b")},
                parameters=parameters,
                initial={k: part["initial"][k] for k in VARIABLES[kind]})


def beam_node_names(name, elements):
    """Use the beam's own namespace for its section pose and velocity tracks."""
    return tuple(f"{name}.node{i}" for i in range(int(elements) + 1))


def signal_keys(fields):
    """Present the four scalar storage fields as one ordered block signal."""
    for key in fields:
        if key == QUATERNION[0]:
            yield "q"
        elif key not in QUATERNION:
            yield key


def _spring_damper(kind):
    for suffix in dict.fromkeys(JOINT_COEFFICIENTS[kind]):
        linear = kind == "Prismatic" or suffix == "_s"
        yield ("k" + suffix, "N/m" if linear else "N·m/rad", 0, "nonnegative")
        yield ("d" + suffix, "N·s/m" if linear else "N·m·s/rad", 0, "nonnegative")


def _axis(direction="z", prefix="n"):
    return [(prefix + a, "", int(a == direction)) for a in "xyz"]


def interface(component, domain):
    return component(f"Mechanics.{domain}.Interfaces", domain + "MultibodyInterface",
                     domain[0] + "Interface", *_axis("x" if domain == "Translational" else "z"))


def _offset():
    return [("offset_" + axis, "m", 0) for axis in "xyz"]


def components(component):
    """Catalog order also determines the editor's MultiBody categories."""
    for kind, prefix, unit in (("WorldForce", "f", "N"), ("WorldTorque", "t", "N·m")):
        yield component("MultiBody.Sources", kind, kind,
                        *((prefix + axis, unit, 0) for axis in "xyz"), pins=("frame_b",))
    yield component("MultiBody.Sources", "PropellerForce", "PropellerForce", *_axis(),
                    ("CT", "", 0.1), ("CQ", "", 0.01, "nonnegative"),
                    ("rho", "kg/m³", 1.225, "nonnegative"), measurements=PROPELLER_MEASUREMENTS)
    yield gas.jet_force(component, _axis("x"))
    yield gas.intake_drag(component)
    yield component("MultiBody.Sources", "FixedWingForce", "FixedWingForce",
                    ("S", "m²", 1, "positive"), ("rho",
                                                 "kg/m³", 1.225, "nonnegative"),
                    ("incidence", "rad", 0), ("CL0", "",
                                              0), ("CLalpha", "1/rad", 5, "nonnegative"),
                    ("CLmax", "", 1.4, "positive"), ("CD0", "", .02, "nonnegative"),
                    ("k", "", .06, "nonnegative"), *
                    (("wind" + a, "m/s", 0) for a in "XYZ"),
                    pins=("frame_b",))
    frames = ("frame_a", "frame_b")
    for kind, axes in (
        ("Prismatic", _axis("x")), ("Revolute", _axis()), ("Cylindrical", _axis()),
        ("Universal", _axis("x") + _axis("y", "n2")
         ), ("Planar", _axis()), ("Spherical", []),
    ):
        yield component("MultiBody.Joints", kind, kind, *axes, *_offset(), *_spring_damper(kind), pins=frames)
    yield component("MultiBody.Transforms", "FixedTranslation", "FixedTranslation", *_offset(), pins=frames)
    yield component("MultiBody.Transforms", "FixedRotation", "FixedRotation",
                    *_axis(), ("angle", "rad", 0), pins=frames)
    yield component(
        "MultiBody.Body", "Body", "Body", ("m", "kg", 1, "positive"),
        *(("r_CM_" + a, "m", 0.5) for a in "xyz"),
        *(("I_" + axis, "kg·m²", 1 / 6, "positive")
          for axis in ("11", "22", "33")),
        *(("I_" + axis, "kg·m²", 0) for axis in ("21", "31", "32")),
        ("shape", "", 0, "shape"), ("contactShape", "", 0, "contactShape"),
        *(("length" + a, "m", 1, "positive") for a in "XYZ"),
        ("red", "", 53, "rgb"), ("green", "",
                                 128, "rgb"), ("blue", "", 218, "rgb"),
        pins=("frame_a",),
    )
    yield component(
        "MultiBody.Body", "FlexibleBeam", "FlexibleBeam",
        ("length", "m", 1, "positive"), ("elements", "", 6, "beamElements"),
        ("radius", "m", .03, "positive"), ("massPerLength", "kg/m", 1, "positive"),
        ("EA", "N", 500, "positive"), ("GA1", "N", 100,
                                       "positive"), ("GA2", "N", 100, "positive"),
        ("EI1", "N·m²", .5, "nonnegative"), ("EI2", "N·m²", .5, "nonnegative"),
        ("GJ", "N·m²", .4, "nonnegative"),
        *(("kappa" + i, "1/m", 0) for i in "123"),
        ("damping", "s", .0005, "nonnegative"), ("tensionOnly", "", 0, "tensionOnly"),
        ("initialStraightA", "", 0, "nonnegativeInteger"), ("initialStraightB",
                                                            "", 0, "nonnegativeInteger"),
        ("initialRotations", "rad", [], "beamRotations"),
        ("initialStrains", "", [], "beamStrains"),
        ("displayWidth", "m", 0,
         "nonnegative"), ("displayThickness", "m", 0, "nonnegative"),
        ("red", "", 53, "rgb"), ("green", "",
                                 128, "rgb"), ("blue", "", 218, "rgb"),
        pins=frames, measurements=VARIABLES["FlexibleBeam"],
    )
    yield component("MultiBody.Body", "Fixed", "Fixed", pins=("frame_b",))
    yield component("MultiBody.ContactForces", "ContactForce", "ContactForce",
                    ("k", "N/m", 1e4, "positive"), ("c",
                                                    "N·s/m", 100, "nonnegative"),
                    ("mu", "", 0.4, "nonnegative"), ("v_small",
                                                     "m/s", 0.01, "positive"),
                    ("v_static", "m/s", 0, "nonnegative"), ("mu_static",
                                                            "", 0.5, "nonnegative"),
                    ("mu_stribeck", "", 0, "nonnegative"), ("viscous", "N·s/m", 0, "nonnegative"), pins=frames)
    for kind in tire.SPATIAL:
        coefficients = (
            ("B", "", 10, "positive"), ("C", "", 1.9,
                                        "positive"), ("D", "", 1, "positive"), ("E", "", .97),
            ("By", "", 8, "positive"), ("Cy", "", 1.3,
                                        "positive"), ("Dy", "", 1, "positive"), ("Ey", "", -.5),
        ) if kind == "MagicFormulaTire3D" else tire.parameters(kind)
        yield component("MultiBody.ContactForces", kind, kind,
                        ("radius", "m", .3, "positive"), ("groundZ", "m", 0),
                        ("k", "N/m", 200000, "positive"), ("c",
                                                           "N·s/m", 1500, "nonnegative"),
                        *coefficients, ("vLow", "m/s", 1, "positive"), ("slipMin",
                                                                        "", -1.5), ("slipMax", "", 1.5),
                        ("rollingResistance", "", .012,
                         "nonnegative"), ("trail", "m", .045, "nonnegative"),
                        pins=frames)


def validate_geometry(kind, name, params):
    if kind == "FlexibleBeam":
        rotations = params.get("initialRotations", [])
        if not isinstance(rotations, (list, tuple)) or len(rotations) not in (0, params["elements"]):
            raise ValueError(tr("server.beamRotationCount", name=name))
        for i, row in enumerate(rotations, 1):
            if (not isinstance(row, (list, tuple)) or len(row) != 3
                    or not all(type(v) in (int, float) and abs(v) < math.pi for v in row)
                    or math.hypot(*row) >= math.pi):
                raise ValueError(
                    tr("server.beamRotationRow", name=name, row=i))
        strains = params.get("initialStrains", [])
        if not isinstance(strains, (list, tuple)) or len(strains) not in (0, len(rotations)):
            raise ValueError(tr("server.beamStrainCount", name=name))
        for i, row in enumerate(strains, 1):
            if (not isinstance(row, (list, tuple)) or len(row) != 3
                    or not all(type(v) in (int, float) and abs(v) <= sys.float_info.max for v in row)
                    or row[2] <= -1):
                raise ValueError(tr("server.beamStrainRow", name=name, row=i))
        straight = params.get("initialStraightA", 0) + \
            params.get("initialStraightB", 0)
        if not rotations and straight >= params["elements"]:
            raise ValueError(tr("server.beamStraightCount", name=name))
        # Each element represents the shortest relative rotation between its sections.
        curvature = math.hypot(*(params["kappa" + i] for i in "123"))
        if curvature * (params["length"] / params["elements"]) >= math.pi:
            raise ValueError(tr("server.beamCurvature", name=name))
    if kind in tire.SPATIAL:
        tire.validate(name, params)
    if "nx" in params and not any(params["n" + a] for a in "xyz"):
        raise ValueError(tr("server.jointAxis", name=name))
    if kind == "Universal":
        # Normalise first so the parallelism test is independent of input magnitude.
        axes = []
        for prefix in ("n", "n2"):
            axis = [params[prefix + a] for a in "xyz"]
            norm = math.hypot(*axis)
            if not norm or not math.isfinite(norm):
                raise ValueError(tr("server.jointAxis", name=name))
            axes.append([x / norm for x in axis])
        a, b = axes
        if math.hypot(*(a[i - 1] * b[i] - b[i - 1] * a[i] for i in range(3))) < 1e-10:
            raise ValueError(tr("server.universalAxes", name=name))
    if kind != "Body":
        return
    if params["shape"] != 3 and params.get("contactShape", 0):
        raise ValueError(tr("server.contactShapeImport", name=name))
    # Sylvester's criterion on the symmetric inertia at the centre of mass.
    # Scale first to avoid overflow when checking extreme but finite entries.
    elements = [params["I_" + k] for k in ("11", "22", "33", "21", "31", "32")]
    scale = max(map(abs, elements))
    a, b, c, d, e, f = (x / scale for x in elements)
    if a * b <= d * d or a * b * c + 2 * d * e * f <= a * f * f + b * e * e + c * d * d:
        raise ValueError(tr("server.inertiaTensor", name=name))


def quaternion(initial, name):
    q = [initial[key] for key in QUATERNION]
    length = math.hypot(*q)
    if not length or not math.isfinite(length):
        raise ValueError(tr("server.quaternion", name=name))
    return Quaternion(*(x / length for x in q))
