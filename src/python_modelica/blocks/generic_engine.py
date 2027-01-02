"""Throttle control, crankshaft performance and fuel consumption of a generic engine."""

from bisect import bisect_right
import math

from ..i18n import tr
from ..validation import check_number
from .nonlinear_mechanics import table_curve


WRITABLE = {"throttle", "torqueCommand",
            "torqueLoss", "idleSpeed", "redlineSpeed"}
VECTORS = ("speedTable", "torqueTable", "powerTable", "fuelSpeedTable", "fuelTorqueTable",
           "pressureTable", "fuelTable", "bsfcTable", "pressureBsfcTable")
MEASUREMENTS = {
    "phiB": "rad", "wB": "rad/s", "tauB": "N·m", "phiF": "rad", "wF": "rad/s", "tauF": "N·m",
    "w": "rad/s", "trq": "N·m", "availableTorque": "N·m", "actualThrottle": "", "P": "W", "FC": "kg/s",
}
_RPM = 30 / math.pi


def parameters():
    yield "inputMode", "", 0, "engineInput"
    yield "throttle", "", 1, "fraction"
    yield "torqueCommand", "N·m", 100, "nonnegative"
    yield "torqueLoss", "", 0, "fraction"
    yield "model", "", 0, "engineModel"
    yield "engineType", "", 0, "engineType"
    yield "maxPower", "W", 230000, "positive"
    yield "powerSpeed", "rpm", 6858, "positive"
    yield "maxTorque", "N·m", 380, "positive"
    yield "torqueSpeed", "rpm", 4300, "positive"
    yield "maxSpeed", "rpm", 7000, "positive"
    yield "stallSpeed", "rpm", 500, "positive"
    yield "stallThreshold", "rpm", 100, "positive"
    yield "speedTable", "rpm", [500, 1000, 2000, 3000, 4300, 5000, 6000, 7000], "engineTable"
    yield "torqueTable", "N·m", [250, 280, 330, 360, 380, 370, 350, 310], "engineTable"
    yield "powerTable", "W", [10000, 30000, 70000, 110000, 165000, 190000, 220000, 230000], "engineTable"
    yield "interpolation", "", 0, "gearInterpolation"
    yield "inertiaEnabled", "", 0, "engineSwitch"
    yield "J", "kg·m²", 1, "positive"
    yield "initialSpeed", "rpm", 800, "nonnegative"
    yield "lagEnabled", "", 0, "engineSwitch"
    yield "timeConstant", "s", .2, "positive"
    yield "initialThrottle", "", 0, "fraction"
    for prefix, speed in (("idle", 1000), ("redline", 5000)):
        yield prefix + "Enabled", "", 0, "engineSwitch"
        yield prefix + "Speed", "rpm", speed, "positive"
        yield prefix + "Threshold", "rpm", 1, "positive"
        yield prefix + "Time", "s", 1, "positive"

    yield "fuelModel", "", 0, "engineFuel"
    yield "fuelPerRev", "mg/rev", 25, "positive"
    yield "displacement", "cm³", 400, "positive"
    yield "revolutions", "", 2, "engineCycle"
    speed = [1000, 2000, 3000, 4000, 5000, 6000]
    torque = [0, 80, 160, 200, 240, 320, 360, 400]
    pressure = [0, 250, 500, 625, 750, 1000, 1150, 1250]
    yield "fuelSpeedTable", "rpm", speed, "engineTable"
    yield "fuelTorqueTable", "N·m", torque, "engineTable"
    yield "pressureTable", "kPa", pressure, "engineTable"
    # Illustrative maps with the lowest specific consumption near mid-speed and high load.
    bsfc = [[round(255 + 4 * ((n - 3500) / 1000)**2 + 175 *
                   ((t - 300) / 300)**2) for t in torque] for n in speed]
    flow = [[round(.3 + t * n / _RPM * c / 3.6e6, 3) for t, c in zip(torque, row)]
            for n, row in zip(speed, bsfc)]
    yield "fuelTable", "g/s", flow, "engineTable"
    yield "bsfcTable", "g/kWh", bsfc, "engineTable"
    yield "pressureBsfcTable", "g/kWh", [row.copy() for row in bsfc], "engineTable"
    yield "fuelInterpolation", "", 0, "gearInterpolation"


def state_initials(p):
    """Throttle and governor states are integrated only when enabled."""
    return {prefix + "State": value for prefix, value in
            (("lag", p["initialThrottle"]), ("idle", 0.), ("redline", 1.)) if p[prefix + "Enabled"]}


def _series(name, key, values, size=None):
    if not isinstance(values, (list, tuple)) or (size is not None and len(values) != size):
        raise ValueError(tr("server.engineTable", name=name, field=key))
    label = tr("server.parameter", name=name, field=key)
    for value in values:
        check_number(value, label)
        if value < 0:
            raise ValueError(
                tr("server.nonnegativeParameter", name=name, field=key))


def validate_control(name, idle, redline):
    if idle >= redline:
        raise ValueError(tr("server.engineControl", name=name))


def validate(name, params):
    """Check speed limits, controller options and calibration axes."""
    options = {"model": (0, 1, 2), "engineType": (
        0, 1, 2), "fuelModel": (0, 1, 2, 3, 4), "revolutions": (1, 2)}
    for key in (*options, "inputMode", "interpolation", "fuelInterpolation",
                "inertiaEnabled", "lagEnabled", "idleEnabled", "redlineEnabled"):
        choices = options.get(key, (0, 1))
        if params[key] not in choices:
            raise ValueError(tr("server.mechanicalOption", name=name,
                             field=key, options=", ".join(map(str, choices))))
    if not params["stallThreshold"] < params["stallSpeed"] < params["maxSpeed"]:
        raise ValueError(tr("server.engineLimits", name=name))
    if (params["model"] == 0 and params["engineType"] == 2
            and params["maxTorque"] * params["torqueSpeed"] / _RPM >= params["maxPower"]):
        raise ValueError(tr("server.enginePeak", name=name))
    if params["idleEnabled"] and params["redlineEnabled"]:
        validate_control(name, params["idleSpeed"], params["redlineSpeed"])

    fuel = params["fuelModel"]
    smooth = fuel >= 2 and params["fuelInterpolation"]
    for key, active in (("speedTable", params["model"] and params["interpolation"]),
                        ("fuelSpeedTable", smooth), ("fuelTorqueTable",
                                                     smooth and fuel != 4),
                        ("pressureTable", smooth and fuel == 4)):
        axis = params[key]
        _series(name, key, axis)
        minimum = 3 if active else 2
        if len(axis) < minimum or any(a >= b for a, b in zip(axis, axis[1:])):
            raise ValueError(
                tr("server.engineAxis", name=name, field=key, minimum=minimum))
    for key in ("torqueTable", "powerTable"):
        _series(name, key, params[key], len(params["speedTable"]))
    for key in ("fuelTable", "bsfcTable", "pressureBsfcTable"):
        data = params[key]
        if not isinstance(data, (list, tuple)) or len(data) != len(params["fuelSpeedTable"]):
            raise ValueError(tr("server.engineTable", name=name, field=key))
        width = len(params["pressureTable" if key ==
                    "pressureBsfcTable" else "fuelTorqueTable"])
        for row in data:
            _series(name, key, row, width)


def _wide_open(name, p):
    """Available crank torque before applying speed limits."""
    if p["model"]:
        power = p["model"] == 2
        values = p["powerTable" if power else "torqueTable"]
        curve = table_curve(name, p["speedTable"],
                            values, p["interpolation"], 1)
        return (lambda rpm: curve(rpm) * _RPM / rpm) if power else curve

    peak = p["powerSpeed"]
    if p["engineType"] == 2:
        # Fit the power cubic to both maxima. The larger root puts the
        # torque maximum strictly below the speed at maximum power.
        power, torque = p["maxPower"], p["maxTorque"]
        peak = power / torque * _RPM * \
            (3 + math.sqrt(9 - 8 * torque *
             p["torqueSpeed"] / _RPM / power)) / 4
        r = p["torqueSpeed"] / peak
        a, b, c = (3 - 4 * r) / (2 * (1 - r)), r / (1 - r), -.5 / (1 - r)
    elif p["engineType"] == 1:
        a, b, c = .6526, 1.6948, -1.3474
    else:
        a, b, c = 1., 1., -1.
    scale = p["maxPower"] * _RPM / peak

    def torque_curve(rpm):
        x = rpm / peak
        return max(0., scale * (a + x * (b + c * x)))

    return torque_curve


def _slope(h, m, adjacent_h, adjacent_m, endpoint):
    """One shape-preserving Hermite slope across speed rows of a fuel map."""
    if endpoint:
        slope = m + h * (m - adjacent_m) / (h + adjacent_h)
        return 0. if slope * m <= 0 else math.copysign(min(abs(slope), 3 * abs(m)), m)
    if m * adjacent_m <= 0:
        return 0.
    a, b = 2 * adjacent_h + h, adjacent_h + 2 * h
    return (a + b) / (a / m + b / adjacent_m)


def _fuel_map(name, p):
    """Interpolate across load first, then engine speed, clamping both axes."""
    mode = p["fuelModel"]
    if mode < 2:
        return None
    speed = p["fuelSpeedTable"]
    load = p["pressureTable" if mode == 4 else "fuelTorqueTable"]
    data = p[{2: "fuelTable", 3: "bsfcTable", 4: "pressureBsfcTable"}[mode]]
    smooth = p["fuelInterpolation"]
    rows = [table_curve(name, load, row, smooth, 1) for row in data]
    # Work per cycle / swept volume gives brake mean effective pressure.
    load_scale = math.tau * p["revolutions"] * 1000 / \
        p["displacement"] if mode == 4 else 1.

    def lookup(rpm, torque):
        x = torque * load_scale
        if rpm <= speed[0]:
            return rows[0](x)
        if rpm >= speed[-1]:
            return rows[-1](x)
        i = bisect_right(speed, rpm) - 1
        h = speed[i + 1] - speed[i]
        t = (rpm - speed[i]) / h
        y0, y1 = rows[i](x), rows[i + 1](x)
        if not smooth:
            return y0 + t * (y1 - y0)

        # Each tangent needs only one neighbouring interval. Avoid building
        # a new spline at every ODE stage as the engine load changes.
        left = right = None
        if i > 0:
            width = speed[i] - speed[i - 1]
            left = width, (y0 - rows[i - 1](x)) / width
        if i + 2 < len(speed):
            width = speed[i + 2] - speed[i + 1]
            right = width, (rows[i + 2](x) - y1) / width
        slope = (y1 - y0) / h
        m0 = _slope(h, slope, *(left or right), left is None)
        m1 = _slope(h, slope, *(right or left), right is None)
        u = 1 - t
        return u * u * ((1 + 2 * t) * y0 + t * h * m0) + t * t * ((1 + 2 * u) * y1 - u * h * m1)

    return lookup


def _running(rpm, p):
    """Cubic shoulders leave the full speed range and both endpoints unchanged."""
    margin = min(rpm - p["stallSpeed"], p["maxSpeed"] - rpm)
    x = min(1., max(0., 1 + margin / p["stallThreshold"]))
    return x * x * (3 - 2 * x)


def _governor(rpm, target, state, threshold, time):
    return (.5 * (1 - math.tanh(4 * (rpm - target) / threshold)) - state) / time


def make_lookup(configurations):
    """Return torque, power, fuel flow and throttle state rates at one solver stage."""
    engines = [(p, _wide_open(name, p), _fuel_map(name, p))
               for name, p in configurations]

    def evaluate(index, w, throttle, torque_command, torque_loss, idle_speed, redline_speed,
                 lag_state, idle_state, redline_state):
        p, curve, fuel = engines[index]
        rpm = w * _RPM
        running = _running(rpm, p)
        available = running * curve(rpm) if running else 0.
        if p["inputMode"]:
            throttle = min(1., torque_command / available) if available else 0.

        lag_rate = idle_rate = redline_rate = 0.
        if p["idleEnabled"]:
            idle_rate = _governor(
                rpm, idle_speed, idle_state, p["idleThreshold"], p["idleTime"])
            throttle = max(throttle, idle_state)
        if p["redlineEnabled"]:
            redline_rate = _governor(
                rpm, redline_speed, redline_state, p["redlineThreshold"], p["redlineTime"])
            throttle = min(throttle, redline_state)
        actual = min(1., max(0., throttle))
        if p["lagEnabled"]:
            lag_rate = (actual - lag_state) / p["timeConstant"]
            actual = min(1., max(0., lag_state))

        torque = available * actual * (1 - torque_loss)
        power = torque * w
        flow = 0.
        if running:
            if p["fuelModel"] == 1:
                flow = p["fuelPerRev"] * rpm / 60 * 1e-6 * running
            elif p["fuelModel"] == 2:
                flow = fuel(rpm, torque) * 1e-3 * running
            elif fuel:
                flow = fuel(rpm, torque) * power / 3.6e9  # g/kWh × W to kg/s
        return torque, available, actual, power, flow, lag_rate, idle_rate, redline_rate

    return evaluate
