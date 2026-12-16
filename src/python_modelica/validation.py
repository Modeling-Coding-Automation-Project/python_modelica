"""Primitive checks shared by diagrams and simulation settings."""

import sys

from .i18n import tr


def check_fields(obj, required, label, *, optional=frozenset()):
    if not isinstance(obj, dict) or not required <= obj.keys() <= required | optional:
        if not required:
            raise ValueError(tr("server.unexpectedFields", label=label))
        keys = tr("server.listSeparator").join(sorted(required))
        raise ValueError(tr("server.fields", label=label, keys=keys))
    return obj


def check_number(value, label):
    if type(value) in (int, float) and abs(value) <= sys.float_info.max:
        return
    raise ValueError(tr("server.finite", label=label))
