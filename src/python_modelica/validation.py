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


def _vector3(value):
    return isinstance(value, list) and len(value) == 3 and all(_finite(v) for v in value)


def validate_camera(camera: object) -> dict:
    if (not isinstance(camera, dict) or camera.keys() - {"followPosition"} != {"target", "distance", "yaw", "pitch"}
            or not _vector3(camera["target"])
            or not all(_finite(camera[k]) for k in ("distance", "yaw", "pitch"))
            or camera["distance"] <= 0 or abs(camera["pitch"]) > math.pi / 2):
        raise ValueError(tr("mechanism.invalidCamera"))
    if "followPosition" in camera:
        follow = camera["followPosition"]
        if (not isinstance(follow, dict) or follow.keys() != {"name", "offset"}
                or not isinstance(follow["name"], str) or not follow["name"].strip()
                or not _vector3(follow["offset"])):
            raise ValueError(tr("mechanism.invalidCamera"))
    return camera
