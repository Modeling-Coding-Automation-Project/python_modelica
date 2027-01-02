"""Fixed-shape solves and matrix products inside generated network operators."""

import numpy as np


def _coefficients(size, data):
    # Keep all live coefficients, including a valve initially set to zero.
    # Each row ends in a right-hand side, which is never part of the mask.
    entries = [not (x.is_Number and x.is_zero) for x in data]
    return np.asarray(entries, dtype=bool).reshape(size, -1)[:, :-1]


def _fluid_masks(nodes, fields, two_phase):
    # Both layouts have seven fields per branch. Only non-storage links
    # transport a neighboring node's unknown energy, in either direction.
    mixing = np.eye(nodes, dtype=bool)
    chambers = []
    for i in range(0, len(fields), 7):
        a, b = int(fields[i]), int(fields[i + 1])
        if b < 0:  # Reservoir or receiver boundary.
            continue
        # Type 1 prescribes the outlet state. Turbines (type 2) transport
        # upstream enthalpy and use the same pressure stencil as resistances.
        if fields[i + (5 if two_phase else 3)] != 1:
            mixing[a, b] = mixing[b, a] = True
        elif two_phase:
            chambers.append((a, b))
    yield nodes, mixing

    # With no chambers the pressure solve has the same size and its
    # conductance pattern is already covered by the mixing mask.
    if chambers:
        size = nodes + len(chambers)
        pressure = np.zeros((size, size), dtype=bool)
        pressure[:nodes, :nodes] = mixing
        for index, (a, b) in enumerate(chambers, nodes):
            # Each chamber adds one unknown flow and one pressure constraint.
            pressure[index, a] = pressure[a, index] = True
            pressure[index, b] = pressure[b, index] = True
        yield size, pressure


def _switch_masks(name, args):
    """A maps branch gaps to voltages, C to gate-source voltages."""
    n = int(args[6] if name == "_FetGaps" else args[4])
    width = n * (n + 1)
    a = _coefficients(n, args[-width:])
    mask = a | np.eye(n, dtype=bool)
    gates = None
    if name == "_FetGaps" and args[5]:
        first, count = sum(map(int, args[:5])), int(args[5])
        gates = _coefficients(count, args[-width - count * (n + 1):-width])
        mask[first:first + count] |= gates
    return n, a, mask, gates


def _operator_masks(name, args):
    if name in ("_SwitchingGaps", "_FetGaps"):
        # The device parameters precede [A | b]. All possible active
        # tangents and diode clamps use entries from I, A or C.
        size, _, mask, _ = _switch_masks(name, args)
        yield size, mask
    elif name == "_LiquidBalance":
        size, curves = map(int, args[:2])
        if size > 1 and not curves:  # Scalar and nonlinear roots use other algorithms.
            yield size, _coefficients(size, args[2:])
    elif name == "_RadiationTemperatures":
        size = int(args[0])
        if size > 1:
            # The Newton matrix is A + B * (4 T**3), column by column.
            rows = _coefficients(size, args[1:])
            yield size, rows[:, :size] | rows[:, size:]
    elif name in ("_TLStreams", "_TPNetwork"):
        yield from _fluid_masks(int(args[0]), args[1:], name == "_TPNetwork")


def _operator_products(name, args):
    if name in ("_SwitchingGaps", "_FetGaps"):
        n, a, mask, gates = _switch_masks(name, args)
        yield f"complement_{n}", a
        yield f"switch_{n}", a
        yield f"error_{n}", mask
        if gates is not None:
            yield f"gates_{n}_{len(gates)}", gates
    elif name == "_LiquidBalance":
        n, count = map(int, args[:2])
        split = 2 + n * (n + count + 1)
        if count:
            # Each nonlinear branch has two [C | d] rows and four law parameters.
            width = 2 * (n + 1) + 4
            pressure = [x for i in range(split, len(args), width)
                        for x in args[i:i + width - 4]]
            yield f"drops_{n}_{count}", _coefficients(2 * count, pressure)
            yield f"residual_{n}_{count}", _coefficients(n, args[2:split])
        elif n > 1:
            yield f"error_{n}", _coefficients(n, args[2:])
    elif name == "_RadiationTemperatures" and args[0] > 1:
        n = int(args[0])
        rows = _coefficients(n, args[1:])
        yield f"residual_{n}_{n}", rows
        yield f"scale_{n}", rows
        yield f"jacobian_{n}", rows


def _union(expressions, extract):
    import sympy as sp

    # Some operator classes are defined inside the project's generated module.
    operators = {op for expr in expressions for op in expr.atoms(sp.Function)}
    masks = {}
    for op in operators:
        for key, mask in extract(op.func.__name__, op.args):
            if key in masks:
                masks[key] |= mask
            else:
                masks[key] = mask.copy()
    return {key: mask.tolist() for key, mask in sorted(masks.items())}


def network_masks(expressions) -> dict[int, list[list[bool]]]:
    """Union all possible nonzeros for each fixed-size C++ solve."""
    return _union(expressions, _operator_masks)


def network_products(expressions) -> dict[str, list[list[bool]]]:
    """Use the same kernel for all products with the same law and dimensions."""
    return _union(expressions, _operator_products)


def add_products(source, products):
    """Emit kernels for the device iterations, without importing SymPy at runtime."""
    for name, mask in sorted(products.items()):
        mask = np.asarray(mask, dtype=bool)
        n, m = mask.shape
        vector = (n, 1)
        kind = name.split("_", 1)[0]
        if kind == "complement":
            source.function(name, dict(a=mask),
                            f"pm::to_numpy(PythonNumpy::make_DiagMatrixIdentity<double, {n}>() - a)")
        elif kind == "switch":
            source.function(name, dict(a=mask, d=vector, b=vector),
                            "[&]() { const auto x = a * d + b; return pybind11::make_tuple("
                            "pm::to_numpy(x, true), pm::to_numpy(d - x, true)); }()")
        elif kind in ("drops", "gates", "error"):
            sign = "-" if kind == "error" else "+"
            source.function(name, dict(a=mask, x=(m, 1), b=vector),
                            f"pm::to_numpy(a * x {sign} b, true)")
        else:
            # [A | B] represents A*x + B*y in pressure and radiation balances.
            a, b = mask[:, :n], mask[:, n:]
            if kind == "jacobian":
                entries = ", ".join(f"d.get<{i}, 0>()" for i in range(n))
                source.function(name, dict(a=a, b=b, d=vector),
                                f"pm::to_numpy(a + b * PythonNumpy::make_DiagMatrix<{n}>({entries}))")
            else:
                formula = "c + a * x + b * y" if kind == "scale" else "a * x + b * y - c"
                source.function(name, dict(a=a, x=vector, b=b, y=(m - n, 1), c=vector),
                                f"pm::to_numpy({formula}, true)")
