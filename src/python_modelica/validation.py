"""Primitive checks shared by diagrams and simulation settings."""

import math
import re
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
    if (not isinstance(camera, dict)
            or camera.keys() - {"followPosition", "followRotation", "navball"} != {"target", "distance", "yaw", "pitch"}
            or not isinstance(camera.get("navball", False), bool)
            or not _vector3(camera["target"])
            or not all(_finite(camera[k]) for k in ("distance", "yaw", "pitch"))
            or camera["distance"] <= 0 or abs(camera["pitch"]) > math.pi / 2):
        raise ValueError(tr("mechanism.invalidCamera"))
    for mode, vector in (("followPosition", "offset"), ("followRotation", "anchor")):
        if mode not in camera:
            continue
        follow = camera[mode]
        fields = {"name", vector} if mode == "followPosition" else {
            "name", vector, "quaternion"}
        if (not isinstance(follow, dict) or follow.keys() != fields
                or not isinstance(follow["name"], str) or not follow["name"].strip()
                or not _vector3(follow[vector])):
            raise ValueError(tr("mechanism.invalidCamera"))
    if "followRotation" in camera:
        rotation = camera["followRotation"]
        q = rotation["quaternion"]
        if (not isinstance(q, list) or len(q) != 4 or not all(_finite(v) for v in q) or not any(q)
                or ("followPosition" in camera and camera["followPosition"]["name"] != rotation["name"])):
            raise ValueError(tr("mechanism.invalidCamera"))
    return camera


def _waveform_items(items, fields):
    """Keep signal and trace keys unique within their respective ordered lists."""
    if not isinstance(items, list):
        raise ValueError(tr("server.invalidWaveforms"))
    keys = set()
    for item in items:
        if (not isinstance(item, dict) or item.keys() != fields
                or not isinstance(item["key"], str) or not item["key"] or item["key"] in keys):
            raise ValueError(tr("server.invalidWaveforms"))
        keys.add(item["key"])
        yield item


def validate_waveforms(settings: object) -> dict:
    """Check display settings independently of the availability of result.npz."""
    if (not isinstance(settings, dict) or settings.keys() != {"active", "phasors", "sheets"}
            or type(settings["active"]) is not int or type(settings["phasors"]) is not bool
            or not isinstance(settings["sheets"], list)):
        raise ValueError(tr("server.invalidWaveforms"))
    indices = set()
    for sheet in settings["sheets"]:
        if (not isinstance(sheet, dict) or sheet.keys() - {"name"} != {"index", "layout", "x", "selected"}
                or type(sheet["index"]) is not int or not 1 <= sheet["index"] < 2**53
                or sheet["index"] in indices or not isinstance(sheet["x"], str) or not sheet["x"]
                or sheet["layout"] not in ("stack", "side", "individual", "overlay")):
            raise ValueError(tr("server.invalidWaveforms"))
        if "name" in sheet:
            name = sheet["name"]
            if not isinstance(name, str) or not name.strip() or name.splitlines() != [name]:
                raise ValueError(tr("server.invalidWaveforms"))
        indices.add(sheet["index"])
        for signal in _waveform_items(sheet["selected"], {"key", "traces"}):
            if not signal["traces"]:
                raise ValueError(tr("server.invalidWaveforms"))
            for trace in _waveform_items(signal["traces"], {"key", "label", "color", "dash", "marker"}):
                color = trace["color"]
                if (not isinstance(trace["label"], str)
                        or not (type(color) is int and 0 <= color < 8
                                or isinstance(color, str) and re.fullmatch(r"#[\da-fA-F]{6}", color, re.ASCII))
                        or trace["dash"] not in ("solid", "dash", "dot", "dashdot")
                        or trace["marker"] not in ("", "circle", "square", "triangle-up", "triangle-down",
                                                   "diamond", "cross", "x", "star", "pentagon", "hexagon")):
                    raise ValueError(tr("server.invalidWaveforms"))
    if settings["active"] not in indices:
        raise ValueError(tr("server.invalidWaveforms"))
    return settings
