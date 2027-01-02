"""Signed axial loads for the mechanism viewer's one-axis drives."""

import numpy as np


def interface_vectors(system, columns=None):
    """Yield the joint name, load kind, local unit axis and scalar time series.

    The slider preserves orientation and the hinge rotates about its own axis,
    so the axis in frame A is also expressed by the same components in frame B.
    The viewer can rotate it with the interpolated pose of B at playback time.
    """
    if system is None:
        return
    for joint in system.order:
        if not joint.interface:
            continue
        name, axis = joint.name, joint.n.tolist()
        if joint.interface == "PropellerForce":
            # Show the external load on the hub. Q is a magnitude, while the
            # flange's tau is the torque supplied by the mechanical drive.
            if columns is None:
                speed = system.state.y[system.state.split:][joint.speeds]
                thrust, drag = joint.propeller_load(speed)
                yield name, "force", axis, thrust
                yield name, "torque", axis, -np.copysign(drag, speed)
            else:
                thrust = columns(name, ("T",), optional=True)
                if thrust is not None:
                    yield name, "force", axis, thrust[:, 0]
                drag = columns(name, ("Q", "w"), optional=True)
                if drag is not None:
                    yield name, "torque", axis, -np.copysign(drag[:, 0], drag[:, 1])
        elif columns is not None:
            # The positive effort always acts on B, including when the solver
            # traverses this edge in reverse. Pose-only logs omit this channel.
            kind, field = ("force", "f") if joint.kind == "Prismatic" else (
                "torque", "tau")
            effort = columns(name, (field,), optional=True)
            if effort is not None:
                yield name, kind, axis, effort[:, 0]
