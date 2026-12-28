"""Input current of voltage-regulated DC-DC converters."""

import math

from ..i18n import tr


def dc_input(source_voltage, power, drop=0):
    """Use the high-voltage solution, continuous through zero load and regeneration."""
    # V = Vs - sum(Rj * Pj) / V. The drop argument has units of V².
    voltage = source_voltage
    if drop:
        discriminant = source_voltage**2 - 4 * drop
        if discriminant < 0:
            raise ValueError(tr("server.dcInput"))
        voltage = (source_voltage + math.sqrt(discriminant)) / 2
    if voltage < 1:
        raise ValueError(tr("server.dcInput"))
    return power / voltage
