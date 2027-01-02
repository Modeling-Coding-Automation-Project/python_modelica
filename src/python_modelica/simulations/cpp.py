"""Native matrix operations and multibody kernels for one simulation.

Masks describe *possible* nonzeros. They come from symbolic expressions,
immutable body coefficients and connectivity, never from a sampled state.
RK4 kernels also encode the symbolic stage equations. Parameter values
remain runtime inputs.
"""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import indent
from types import SimpleNamespace

import numpy as np

from . import cpp_build, svd_structure


def _deploy():
    if warning := cpp_build.library_warning():
        raise ValueError(warning)
    path = cpp_build.EXTERNAL_LIBRARIES / cpp_build.NUMPY_DEPLOY
    spec = spec_from_file_location("numpy_deploy", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.NumpyDeploy


def _matrix_mask(mask):
    return np.ones(mask, dtype=bool) if isinstance(mask, tuple) else np.asarray(mask, dtype=bool)


def _lu_blocks(mask):
    """Fit independent diagonal regions into small fixed-coordinate LU solves."""
    n = len(mask)
    if n <= np.iinfo(np.uintp).bits:
        return (mask,)
    # A cut is valid only when neither off-diagonal rectangle can contain
    # a nonzero. Keep the original ordering, including the order of pivot ties.
    edges = mask | mask.T
    np.fill_diagonal(edges, True)
    reach = np.maximum.accumulate(n - edges[:, ::-1].argmax(axis=1))
    cuts = np.flatnonzero(reach == np.arange(1, n + 1)) + 1
    # Pack consecutive regions so repeated small blocks share a matrix type.
    # At 24 rows even a full pattern fits the fixed-step pruning budget.
    limit = 24
    blocks = []
    start = end = 0
    for cut in cuts:
        if cut - end > limit:
            return (mask,)
        if cut - start > limit:
            blocks.append(mask[start:end, start:end])
            start = end
        end = cut
    blocks.append(mask[start:, start:])
    return tuple(blocks)


class _Source:
    """Intern matrix types across operations, including identical CSR patterns."""

    def __init__(self):
        self.patterns = {}
        self.functions = []
        self.solvers = []
        self.linear_solves = []
        self.has_svd = False

    def matrix(self, mask):
        mask = _matrix_mask(mask)
        key = mask.shape, mask.tobytes()
        if key not in self.patterns:
            self.patterns[key] = (f"matrix_{len(self.patterns)}", mask)
        # NumpyDeploy appends the Python variable name to the file name.
        return self.patterns[key][0] + "_slots"

    def function(self, name, inputs, result):
        # Names and expressions are exclusively supplied by the generator.
        args = ", ".join(f"const pm::Array &in_{key}" for key in inputs)
        lines = [f'    m.def("{name}", []({args}) {{']
        for key, shape in inputs.items():
            lines.append(
                f"        const auto {key} = pm::from_numpy<{self.matrix(shape)}::type>(in_{key});")
        lines.extend([f"        return {result};", "    });"])
        self.functions.append("\n".join(lines))

    def solve(self, name, mask, capacity=1):
        self.solvers.append(name)
        self.linear_solves.append((name, _matrix_mask(mask), capacity))

    def _linear_solver(self, name, mask, capacity, adaptive):
        blocks = (mask,) if adaptive else _lu_blocks(mask)
        types = ", ".join(self.matrix(block) + "::type" for block in blocks)
        layout = types if len(blocks) == 1 else f"pm::BlockDiagonal<{types}>"
        binding = f'    m.def("{name}", &pm::make_solver<{layout}, {capacity}>);'
        if not adaptive and (name.startswith("motion_") or name == "coupled"):
            binding += f'\n    m.def("fixed_{name}", &pm::make_motion_solver<{layout}>);'
        return binding

    def svd(self, name, shape, blocks, rank, *, jacobian):
        """Specialize only the static matrix layouts, leaving values and rank tests live."""
        self.has_svd = True
        m, n = shape
        self.solvers.append(name)
        lines = [f'    m.def("{name}", []() {{',
                 f'        auto plan = std::make_unique<pm::svd::Basis>({m}, {n}, {rank}, {str(jacobian).lower()});']
        for rows, cols, mask in blocks:
            matrix = self.matrix(mask)
            indices = ", ".join(
                "{" + ", ".join(map(str, axis)) + "}" for axis in (rows, cols))
            lines.append(
                f'        plan->add<{matrix}::type, {str(rank < m).lower()}>({indices});')
        self.functions.append("\n".join(
            [*lines, '        plan->prepare();', '        return plan;', '    });']))

    def rk4(self, name, mask, *, n, count, varying, code, network):
        matrix = self.matrix(mask)
        factor = f", const pm::Factorized<{matrix}::type> &lu" if network else ""
        self.functions.append(f"""    m.def("rk4{name}", [](double start, const pm::Array &state,
                              double end, const pm::Array &inputs{factor}) {{
        using Matrix = {matrix}::type;
        auto rate = [&](double t, const pm::Dense<{n}, 1> &z, const double *p) {{
{indent(code, "            ")}
        }};
        return pm::rk4<{n}, {count}, {str(varying).lower()}>(start, state, end, inputs, rate);
    }});""")

    def generate(self, *, multibody=False, adaptive=False):
        deploy = _deploy()
        solves = [self._linear_solver(*spec, adaptive)
                  for spec in self.linear_solves]
        sources = {}
        with TemporaryDirectory() as folder:
            for name, mask in self.patterns.values():
                slots = mask.astype(np.float64)
                # Explicit availability also keeps diagonal patterns sparse.
                available = mask if mask.any() and not mask.all() else None
                header = Path(deploy.generate_matrix_cpp_code(
                    slots, SparseAvailable=available, file_name=name, output_dir=folder))
                sources[header.name] = header.read_text(encoding="utf-8")
        includes = "".join(f'#include "{name}"\n' for name in sources)
        includes += '#include "cpp_outputs.hpp"\n'
        bindings = '    m.def("prepare_outputs", &pm::outputs::prepare);\n'
        if adaptive:
            includes += '#include "cpp_adaptive.hpp"\n'
            bindings += '    pm::adaptive::bind(m);\n'
        if self.has_svd:
            includes += '#include "cpp_svd.hpp"\n'
            bindings += '    pm::svd::bind(m);\n'
        if multibody:
            # All mechanisms share these implementations. Joint connectivity,
            # contact shapes and parameters are data supplied at initialization.
            includes += '#include "cpp_kinematics.hpp"\n#include "cpp_contact.hpp"\n'
            includes += '#include "cpp_mesh_contact.hpp"\n'
            includes += '#include "cpp_beam.hpp"\n'
            includes += '#include "cpp_tire.hpp"\n'
            includes += '#include "cpp_dynamics.hpp"\n'
            includes += '#include "cpp_constraints.hpp"\n'
            bindings += "    pm::bind_kinematics(m);\n    pm::bind_contact(m);\n"
            bindings += "    pm::mesh::bind(m);\n    pm::bind_dynamics(m);\n"
            bindings += "    pm::beam::bind(m);\n    pm::tire::bind(m);\n"
            if not adaptive:
                includes += '#include "cpp_motion.hpp"\n'
                bindings += "    pm::sampled::bind(m);\n    pm::fixed::bind(m);\n"
            bindings += '    m.def("prepare_constraints", &pm::constraints::prepare);\n'
        options = '' if adaptive else '#define PM_FIXED_STEP\n'
        sources["main.cpp"] = (
            '// Structural templates only. Coefficients are supplied at each evaluation.\n' + options +
            '#include "cpp_rk4.hpp"\n' + includes +
            '\nPYBIND11_MODULE(PM_MODULE_NAME, m) {\n' + bindings + "\n".join([*self.functions, *solves]) + '\n}\n')
        return sources


def standalone_integrator():
    """Direct equation solves have no project directory or generated physics."""
    directory = Path.home() / ".cache" / "python_modelica" / "adaptive"
    return cpp_build.build_module(directory, _Source().generate(adaptive=True))


def _mass_mask(system):
    """Only coordinates on a body's path to its root can affect its inertia."""
    n = system.n
    active = svd_structure.paths(system)
    mask = np.zeros((n, n), dtype=bool)
    for node in system.inertias:
        mask |= np.outer(active[node], active[node])
    return mask


def _constraint_svd(source, system):
    mask = svd_structure.constraint_mask(system)
    blocks = svd_structure.blocks(mask)
    source.svd("svd_j", mask.shape, blocks, system.rank, jacobian=True)
    if system.driven:
        ranks = svd_structure.initial_ranks(system, blocks)
        if ranks is not None:
            g = svd_structure.projection_mask(system, blocks, ranks)
            source.svd("svd_g", g.shape, svd_structure.blocks(
                g), system.projection_rank, jacobian=False)


def _augmented(mask, rows):
    """Append a constraint Jacobian and a structurally zero multiplier block."""
    if not rows:
        return mask
    jac = np.ones((rows, len(mask)), dtype=bool)
    return np.block([[mask, jac.T], [jac, np.zeros((rows, rows), dtype=bool)]])


def _motion(source, system, coupling, response):
    from .interfaces import SampledMotion

    n = system.n
    rank = system.rank if system.cuts else 0
    mass = _mass_mask(system)
    if system.contacts:
        # The number of active points can change. Each point still uses two
        # 3 x n Jacobians and a skew-symmetric lever-arm matrix per body.
        skew = ~np.eye(3, dtype=bool)
        source.function("contact_speed", dict(va=(3, n), wa=(3, n), ra=skew,
                                              vb=(3, n), wb=(3, n), rb=skew, u=(n, 1)),
                        "[&]() { const auto a = va - ra * wa; const auto b = vb - rb * wb; "
                        "return pybind11::make_tuple(pm::to_numpy(a), pm::to_numpy(b), "
                        "pm::to_numpy((a - b) * u, true)); }()")
        source.function("contact_force", dict(rhs=(n, 1), a=(3, n), b=(3, n), f=(3, 1)),
                        "pm::to_numpy(rhs + (a.transpose() * f - b.transpose() * f), true)")
        if any(a.kind == b.kind == "sphere" for contact in system.contacts for a, b, _ in contact.pairs):
            source.solve("ellipsoid", np.ones((3, 3), dtype=bool))
    # Projection and the acceleration solve can have different dimensions.
    solves = {}
    if rank:
        _constraint_svd(source, system)
        constraints = sum(len(j.constraint) for j in system.cuts)
        # A verified full row basis needs no dense matrix multiplication.
        if rank < constraints or not source.has_svd:
            source.function("project", dict(p=(rank, constraints), j=(constraints, n), b=(constraints, 1)),
                            "pybind11::make_tuple(pm::to_numpy(p * j), pm::to_numpy(p * b, true))")
        size = system.projection_rank
        solves[n + size] = _augmented(mass, size)
    if coupling is None or not coupling.names:
        solves[n + rank] = _augmented(mass, rank)
    else:
        k = len(coupling.names)
        mapping = coupling.mapping != 0
        if isinstance(coupling, SampledMotion):
            # Condensation may couple any pair of driven coordinates.
            driven = mapping.any(axis=0)
            augmented = mass | np.outer(driven, driven)
            rows = rank + len(coupling.rows)
            mask = _augmented(augmented, rows)
            solves[len(mask)] = mask | solves.get(len(mask), False)
            source.function("add_inertia", dict(m=mass, i=np.outer(driven, driven)),
                            "pm::to_numpy(m + i)")
            source.function("drive", dict(a=(k, k), v=(k, 1)),
                            "pm::to_numpy(a * v, true)")
        else:
            response = np.asarray(response, dtype=bool)
            identity = np.eye(k, dtype=bool)
            source.function("interface", dict(b=mapping, r=response, eye=identity,
                                              f=(k, 1), rhs=(n, 1)),
                            "pybind11::make_tuple(pm::to_numpy(b.transpose() * r), "
                            "pm::to_numpy(eye - r), pm::to_numpy(rhs + b.transpose() * f, true))")
            coupled = np.block(
                [[mass, mapping.T @ response], [mapping, identity | response]])
            mask = _augmented(coupled, rank)
            if rank:
                mask[n:n + k, n + k:] = False
                mask[n + k:, n:n + k] = False
            source.solve("coupled", mask)
    for size, mask in solves.items():
        source.solve(f"motion_{size}", mask)


class MatrixProgram:
    """One instance per simulator, shared by its integration stages and workers."""

    def __init__(self, project, network, balances, affine, *, response=(), products=None, rk4=None):
        self.project = project
        self.response = response
        self.module = None
        self.source = _Source()
        if network:
            self._network_mask = np.asarray(network, dtype=bool)
            self._last_network = (None, None)
            matrix = self.source.matrix(network)
            self.source.functions.append(
                f'    pm::bind_network<{matrix}::type>(m);')
        for n, mask in sorted(balances.items()):
            # Small pressure, flow and switching iterations often alternate
            # among several active sets. Bound storage for larger systems.
            self.source.solve(f"balance_{n}", mask,
                              capacity=8 if n <= 16 else 1)
        if products:
            from .cpp_networks import add_products
            add_products(self.source, products)
        for name, mask in affine.items():
            self.source.function(name, dict(a=mask, x=(len(mask[0]), 1), b=(len(mask), 1)),
                                 "pm::to_numpy(a * x + b, true)")
        for name, step in (rk4 or {}).items():
            mask = network if step["network"] else affine["affine" + name]
            self.source.rk4(name, mask, **step)

    def compile(self, system, coupling, *, adaptive=False):
        multibody = system is not None and (
            system.n > 0 or bool(system.tires or system.contact_surfaces))
        if multibody and system.n:
            _motion(self.source, system, coupling, self.response)
        if self.source.functions or self.source.linear_solves or multibody or adaptive:
            sources = self.source.generate(
                multibody=multibody, adaptive=adaptive)
            native = cpp_build.build_module(self.project, sources)
            # The binary is shared across runs, the numerical factors are not.
            self.module = SimpleNamespace(**vars(native))
            for name in self.source.solvers:
                setattr(self.module, name, getattr(native, name)())
            if multibody:
                system.bind_cpp(self.module)
                if system.n and not adaptive:
                    system.bind_fixed(coupling)

    def network(self, coefficients, rhs):
        return self.network_factor(coefficients)(rhs)

    def network_factor(self, coefficients):
        # Evaluate all live entries, including PWM edges between controller
        # ticks. Keep the snapshot immutable for concurrent simulator views.
        previous, solve = self._last_network
        if previous != coefficients:
            matrix = np.zeros(self._network_mask.shape)
            matrix[self._network_mask] = coefficients
            solve = self.module.network(matrix)
            self._last_network = coefficients, solve
        return solve

    def solve(self, matrix, rhs):
        # Some device laws can also run before the initial loop rank is
        # established. Never send an unexpected dimension to a fixed kernel.
        operation = getattr(
            self.module, f"balance_{len(matrix)}", np.linalg.solve)
        return operation(matrix, rhs)
