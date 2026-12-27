"""Two-mode torque converter with a fixed stator and inward shaft torques."""

from bisect import bisect_right
import math
import sys

import numpy as np

from ..i18n import tr


VECTORS = ("speedRatioTable", "torqueRatioTable", "driveCapacityTable", "coastCapacityTable")
_RPM = 30 / math.pi


def parameters():
    # Simscape Driveline, Torque Converter, Two-mode characteristics (pp. 5–6).
    return (
        ("speedRatioTable", "", [0, .5, .6, .7, .8, .87, .92, .94, .96, .97, 1], "converterTable"),
        ("torqueRatioTable", "", [2.232, 1.5462, 1.4058, 1.2746, 1.1528, 1.0732, 1.0192, 1, 1, 1, 1],
         "converterTable"),
        ("driveCapacityTable", "N·m/rpm²", [
            .72558e-4, .66322e-4, .63463e-4, .59042e-4, .51331e-4, .4144e-4,
            .29287e-4, .22444e-4, .12186e-4, .04386e-4, 0], "converterTable"),
        ("coastCapacityTable", "N·m/rpm²", [
            .5079e-4, .4643e-4, .4442e-4, .4133e-4, .3593e-4, .2901e-4,
            .205e-4, .1571e-4, .0853e-4, .0307e-4, 0], "converterTable"),
        ("capacityScale", "", 1, "nonnegative"),
    )


def validate(name, params):
    """Validate the shared speed axis and both modes' endpoints."""
    columns = [params.get(key) for key in VECTORS]
    speed, torque, drive, coast = columns
    if (any(not isinstance(v, (list, tuple)) or len(v) < 2 or len(v) != len(speed)
            or any(type(x) not in (int, float) or not abs(x) <= sys.float_info.max for x in v)
            for v in columns)
            or speed[0] != 0 or speed[-1] != 1 or any(a >= b for a, b in zip(speed, speed[1:]))
            or min(torque) < 1 or torque[-1] != 1
            or any(min(v) < 0 or v[-1] != 0 for v in (drive, coast))):
        raise ValueError(tr("server.converterTable", name=name))


def torque_converter(wi, wt, scale, speed, torque, drive, coast):
    """Return inward I and T torques, speed ratio and torque multiplication."""
    if isinstance(wi, np.ndarray) or isinstance(wt, np.ndarray):
        evaluate = np.vectorize(lambda i, t: torque_converter(i, t, scale, speed, torque, drive, coast),
                                otypes=[float] * 4)
        return evaluate(wi, wt)

    if wi == wt:
        # Synchronous shafts, including rest, transmit no torque.
        return 0., 0., 1., 1.
    if wi < 0 < wt or wt < 0 < wi:
        # Outside the tabulated quadrant, add each shaft's stall contribution.
        # This brakes both shafts and joins either mode continuously at zero.
        d = drive[0] * (wi * _RPM)**2
        c = coast[0] * (wt * _RPM)**2
        ratio = (torque[0] * d + c) / (d + c) if d + c else 1.
        tau = math.copysign(scale * (d + c), wi)
        return tau, -tau * ratio, 0., ratio

    driving = abs(wi) > abs(wt)
    source, follower = (wi, wt) if driving else (wt, wi)
    sr = follower / source
    j = bisect_right(speed, sr)
    fraction = (sr - speed[j - 1]) / (speed[j] - speed[j - 1])

    def lookup(values):
        return (1 - fraction) * values[j - 1] + fraction * values[j]

    ratio = lookup(torque) if driving else 1.
    # Even individually passive custom data points can give efficiency > 1
    # between knots when interpolating torque ratio linearly.
    if sr * ratio > 1:
        # Leave room for rounding in the two shaft power products.
        ratio = max(1., (1 - 2 * sys.float_info.epsilon) / sr)
    magnitude = scale * lookup(drive if driving else coast) * (source * _RPM)**2
    tau = math.copysign(magnitude, wi if driving else -wt)
    return tau, -tau * ratio, sr, ratio


def make_lookup(tables):
    """Bind the converter curves once for use by generated and direct solvers."""
    def evaluate(index, wi, wt, scale):
        return torque_converter(wi, wt, scale, *tables[index])

    return evaluate
