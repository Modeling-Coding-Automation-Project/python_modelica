"""Batched frame traversal for anchored trees of revolute joints and rigid transforms."""

import numpy as np

from .spatial import Motion, _axis_angle, _conjugate, _kernel, _product, _rotation, _skew, _translate

# Nonnegative indices refer to revolute coordinates in the state vector.
_TRANSLATION = -1
_ROTATION = -2


def revolute_tree(frames, roots, order, n):
    """Pack the fixed topology once and leave joint angles and rates live."""
    if not n or any(frames[node].fixed is None for node in roots):
        return None
    if any(j.kind not in ("Revolute", "FixedTranslation", "FixedRotation") for j in order):
        return None

    nodes = [*roots, *(joint.child for joint in order)]
    rows = {node: i for i, node in enumerate(nodes)}
    origins = np.stack([frames[node].fixed[0] for node in roots])
    initial = np.stack([frames[node].fixed[1] for node in roots])
    links = np.empty((len(order), 3), dtype=np.int64)
    offsets = np.empty((len(order), 3))
    rotations = np.zeros((len(order), 4))
    axes = np.zeros((len(order), 3))
    for i, joint in enumerate(order):
        sign = -1 if joint.reverse else 1
        index = _TRANSLATION
        if joint.kind == "Revolute":
            index = joint.speeds.start
            axes[i] = sign * joint.n
        elif joint.kind == "FixedRotation":
            index = _ROTATION
            rotations[i] = _conjugate(joint.fixed) if joint.reverse else joint.fixed
        # A reversed link undoes the rotation before undoing the translation.
        offsets[i] = sign * joint.offset
        links[i] = rows[joint.parent], index, sign if joint.offset.any() else 0

    def motions(y):
        poses = _traverse(y, n, origins, initial, links, offsets, rotations, axes)
        return {node: Motion(*pose) for node, pose in zip(nodes, poses, strict=True)}

    return motions


@_kernel
def _traverse(y, n, origins, initial, links, offsets, rotations, axes):
    # Only revolute joints have states here. Each angle and rate occupy the
    # same index in the position and velocity halves of y.
    zero = np.zeros((3, n))
    rest = np.zeros(3)
    poses = [(origins[i], initial[i], zero, zero, rest, rest, rest) for i in range(len(origins))]
    for i in range(len(links)):
        parent, index, shift = links[i]
        pos, quat, linear, angular, omega, bias, alpha = poses[parent]
        if shift > 0:
            pos, linear, bias = _translate(pos, quat, linear, angular, omega, bias, alpha,
                                           offsets[i], None, None, None)
        if index >= 0:
            direction = _rotation(quat) @ axes[i]
            angular = angular.copy()
            angular[:, index] += direction
            relative = direction * y[n + index]
            alpha = alpha + _skew(omega) @ relative
            omega = omega + relative
            quat = _product(quat, _axis_angle(axes[i], y[index]))
        elif index == _ROTATION:
            quat = _product(quat, rotations[i])
        if shift < 0:
            pos, linear, bias = _translate(pos, quat, linear, angular, omega, bias, alpha,
                                           offsets[i], None, None, None)
        poses.append((pos, quat, linear, angular, omega, bias, alpha))
    return poses
