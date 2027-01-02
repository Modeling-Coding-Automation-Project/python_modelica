"""Build local Newton-Euler equations and joint constraints for numeric assembly.

The local coordinate of a joint is (R_a.T (x_b - x_a), R_a.T R_b).
All joint constraints are affine in these twelve entries. Kinematics provide
their first and second time derivatives without expanding an entire tree.
"""

from functools import lru_cache

import numpy as np
import sympy as sp

from .flexible_beam import expand_beams
from .joints import FIELDS, Joint
from .spatial import _rotation

_ARGUMENTS = sp.symbols("wx wy wz gx gy gz", real=True)


@lru_cache(maxsize=256)
def _body(values):
    m, x, y, z, xx, yy, zz, xy, xz, yz = (sp.Rational(str(v)) for v in values)
    inertia = sp.Matrix([[xx, xy, xz], [xy, yy, yz], [xz, yz, zz]])
    r = sp.Matrix([x, y, z])
    w, g = sp.Matrix(_ARGUMENTS[:3]), sp.Matrix(_ARGUMENTS[3:])
    a = sp.Matrix(sp.symbols("ax ay az", real=True))
    alpha = sp.Matrix(sp.symbols("alphax alphay alphaz", real=True))
    # All vectors are expressed in the body frame. Shift the balance from
    # the center of mass to the origin where frame loads and joints act.
    force = m * (a + alpha.cross(r) + w.cross(w.cross(r)) - g)
    moment = inertia * alpha + w.cross(inertia * w) + r.cross(force)
    matrix, rhs = sp.linear_eq_to_matrix(force.col_join(moment), [*a, *alpha])
    return matrix.as_immutable(), rhs.as_immutable()


def _joint(joint):
    x = sp.Matrix(sp.symbols("dx dy dz", real=True))
    rot = sp.Matrix(3, 3, sp.symbols("R:9", real=True))
    d = x - sp.Matrix(joint.offset)
    if joint.kind in ("Prismatic", "Cylindrical"):
        position = sp.Matrix(joint.basis) * d
    elif joint.kind == "Planar":
        position = sp.Matrix(joint.n).T * d
    else:
        position = d
    if joint.kind in ("Revolute", "Cylindrical", "Planar"):
        orientation = sp.Matrix(joint.basis) * rot * sp.Matrix(joint.n)
    elif joint.kind == "Universal":
        a, b = map(sp.Matrix, joint.axes)
        orientation = a.T * (rot - sp.eye(3)) * b
    elif joint.kind == "Spherical":
        orientation = sp.zeros(0, 1)
    else:
        target = sp.Matrix(_rotation(joint.fixed)
                           ) if joint.kind == "FixedRotation" else sp.eye(3)
        # The full rotation residual also distinguishes a 180-degree turn.
        # Its velocity Jacobian has three independent rows.
        orientation = (rot - target).reshape(9, 1)
    return sp.linear_eq_to_matrix(position.col_join(orientation), [*x, *rot])


def equations(parts):
    """Return (inertia, applied force) or (relative-pose matrix, target) per block."""
    parts, _ = expand_beams(parts)
    result = {}
    for part in parts:
        kind, name = part["type"], part["name"]
        if kind == "Body":
            fields = ("m", "r_CM_x", "r_CM_y", "r_CM_z", "I_11",
                      "I_22", "I_33", "I_21", "I_31", "I_32")
            result[name] = _body(tuple(part["parameters"][key]
                                 for key in fields))
        elif kind in FIELDS:
            result[name] = _joint(Joint(part))
    return result


@lru_cache(maxsize=256)
def _compile_force(force):
    return sp.lambdify(_ARGUMENTS, force, modules="numpy", cse=True)


def numerical(parts):
    """Direct simulation uses the same coefficients as the generated file."""
    parts, _ = expand_beams(parts)
    result = {}
    kinds = {p["name"]: p["type"] for p in parts}
    for name, (matrix, rhs) in equations(parts).items():
        value = (_compile_force(tuple(rhs)) if kinds[name] == "Body"
                 else np.array(rhs, dtype=float).ravel())
        result[name] = np.array(matrix, dtype=float), value
    return result


def source(parts, laws):
    """Specialize dimensions and inertias once, leaving velocity and gravity live."""
    parts, _ = expand_beams(parts)
    for i, part in enumerate(parts):
        name = part["name"]
        if name not in laws:
            continue
        matrix, rhs = laws[name]
        rows = np.array(matrix, dtype=float).tolist()
        if part["type"] == "Body":
            temps, vector = sp.cse(
                list(rhs), symbols=sp.numbered_symbols("tmp"))
            lines = [f"def _load_{i}(wx, wy, wz, gx, gy, gz):"]
            lines.extend(
                f"    {key} = {sp.pycode(expr)}" for key, expr in temps)
            lines.append("    return np.array([")
            lines.extend(f"        {sp.pycode(expr)}," for expr in vector)
            lines.append("    ])")
            yield name, rows, "\n".join(lines), f"_load_{i}"
        else:
            yield name, rows, "", f"np.array({np.array(rhs, dtype=float).ravel().tolist()})"
