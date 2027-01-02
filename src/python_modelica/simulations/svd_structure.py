"""Fixed sparsity of the relative-motion constraints in the native solver."""

import numpy as np


def paths(system):
    """Generalized speeds on each frame's path to its root, in tree order."""
    active = {node: np.zeros(system.n, dtype=bool) for node in system.roots}
    for node, (_, speeds) in system.state.bases.items():
        active[node][speeds] = True
    for joint in system.order:
        active[joint.child] = active[joint.parent].copy()
        active[joint.child][joint.speeds] = True
    return active


def constraint_mask(system):
    """A cut measures relative motion, so any shared rigid motion cancels."""
    active = paths(system)
    mask = np.empty((sum(len(j.constraint)
                    for j in system.cuts), system.n), dtype=bool)
    start = 0
    for joint in system.cuts:
        end = start + len(joint.constraint)
        mask[start:end] = active[joint.a] ^ active[joint.b]
        start = end
    return mask


def blocks(mask):
    """Connected row/column sets in first-row order, omitting empty rows and columns."""
    remaining = mask.any(axis=1)
    result = []
    while remaining.any():
        rows = np.zeros_like(remaining)
        cols = np.zeros(mask.shape[1], dtype=bool)
        frontier = np.zeros_like(remaining)
        frontier[remaining.argmax()] = True
        while frontier.any():
            rows |= frontier
            remaining[frontier] = False
            new_cols = mask[frontier].any(axis=0) & ~cols
            cols |= new_cols
            frontier = mask[:, new_cols].any(axis=1) & remaining
        rr = tuple(np.flatnonzero(rows).tolist())
        cc = tuple(np.flatnonzero(cols).tolist())
        result.append((rr, cc, mask[np.ix_(rr, cc)]))
    return result


def initial_ranks(system, j_blocks):
    """Sizes of the compressed blocks at assembly, or None if splitting changes rank."""
    capacities = tuple(min(mask.shape) for _, _, mask in j_blocks)
    if sum(capacities) == system.rank:
        return capacities
    if sum(capacities) < system.rank:
        return None
    if len(j_blocks) == 1:
        return (system.rank,)

    # The trace of each diagonal block of U_r U_r.T is its rank. This
    # remains true if equal singular values mix vectors from several blocks.
    traces = [system.initial_row_weights[list(
        rows)].sum() for rows, _, _ in j_blocks]
    ranks = tuple(round(trace) for trace in traces)
    if any(abs(trace - rank) > 1e-7 for trace, rank in zip(traces, ranks)):
        return None
    return ranks if sum(ranks) == system.rank else None


def projection_mask(system, j_blocks, ranks):
    """Independent J rows followed by the prescribed speeds."""
    mask = np.zeros((system.rank + len(system.driven), system.n), dtype=bool)
    if system.rank == sum(len(j.constraint) for j in system.cuts):
        # A full-row-rank J passes through in its original order, uncompressed.
        mask[:system.rank] = constraint_mask(system)
    else:
        start = 0
        for (_, cols, _), rank in zip(j_blocks, ranks, strict=True):
            # Left singular vectors can mix all the rows within their block.
            mask[start:start + rank, cols] = True
            start += rank
    for row, col in enumerate(system.driven, start=system.rank):
        mask[row, col] = True
    return mask
