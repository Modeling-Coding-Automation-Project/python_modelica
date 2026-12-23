"""Primitive checks shared by diagrams and simulation settings."""

import math
import sys

from .i18n import tr


def check_fields(obj, required, label, *, optional=frozenset()):
    if not isinstance(obj, dict) or not required <= obj.keys() <= required | optional:
        if not required:
            raise ValueError(tr("server.unexpectedFields", label=label))
        keys = tr("server.listSeparator").join(sorted(required))
        raise ValueError(tr("server.fields", label=label, keys=keys))
    return obj


def _finite(value):
    return type(value) in (int, float) and abs(value) <= sys.float_info.max


def check_number(value, label):
    if _finite(value):
        return
    raise ValueError(tr("server.finite", label=label))


def validate_camera(camera: object) -> dict:
    if (not isinstance(camera, dict) or camera.keys() != {"target", "distance", "yaw", "pitch"}
            or not isinstance(camera["target"], list) or len(camera["target"]) != 3
            or not all(_finite(v) for v in camera["target"])
            or not all(_finite(camera[k]) for k in ("distance", "yaw", "pitch"))
            or camera["distance"] <= 0 or abs(camera["pitch"]) > math.pi / 2):
        raise ValueError(tr("mechanism.invalidCamera"))
    return camera
