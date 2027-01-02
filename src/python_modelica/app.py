"""Application factory and local development server."""

import argparse
import gzip
import json
import os
import shutil
import subprocess
from functools import cache
from pathlib import Path
from threading import Lock, Thread
from urllib.parse import urlsplit

from flask import Flask, abort, g, render_template, request, send_file, send_from_directory
from werkzeug.serving import make_server

from . import codegen
from .editor import EditorBridge, create_editor_blueprint
from .blocks.refrigerants import fluid_options
from .blocks import gas_properties, isothermal_liquid_properties, thermal_liquid_properties
from .blocks.electrical import CATALOG, KEYWORDS, PORT, SUBSYSTEM, validate_diagram
from .i18n import COOKIE, DEFAULT, current_language, language, messages, tr
from .libraries import load_diagram
from .mechanism import create_mechanism_blueprint
from .mechanism_video import create_video_blueprint
from .projects import DesktopProjectStore, MAX_DIAGRAM_BYTES, ProjectStore, create_projects_blueprint
from .simulations.cpp_build import library_warning
from .simulations.results import create_results_blueprint
from .simulations.settings import DEFAULT_SETTINGS
from .validation import check_fields, check_number

HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = HERE.parents[1] / "work"
THEME_COOKIE = "pm_theme"
_HELP_LOCK = Lock()
# Avoid relying on the Windows registry's file associations for the offline site.
_HELP_TYPES = {
    ".html": "text/html", ".css": "text/css", ".txt": "text/plain",
    ".json": "application/json", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
}


@cache
def _help_root():
    """Build once on first use across the three servers. The EXE includes the site."""
    if codegen.EMBEDDED:
        return HERE.parent / "help"
    directory = HERE.parents[1] / "build/help"
    try:
        from tools.build_help import build
    except ModuleNotFoundError:
        if not (directory / "documents/README.html").is_file():
            abort(503, description=tr("app.helpPackages"))
    else:
        build(directory)
    return directory


def build_frontend():
    if codegen.EMBEDDED:
        # The EXE ships the compiled entry points without the TypeScript sources.
        for name in ("app.js", "viewer.js", "mechanism.js"):
            asset = HERE / "static/build" / name
            if not asset.is_file():
                raise FileNotFoundError(asset)
        return
    compiler = shutil.which("tsc")
    if not compiler:
        raise RuntimeError(tr("app.typescript"))
    subprocess.run([compiler, "--project", str(HERE)], check=True)


def _local_app(screen, root, bridge) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
    app.json.sort_keys = False
    app.jinja_env.globals.update(tr=tr, screen=screen, desktop=isinstance(root, DesktopProjectStore),
                                 ports=bridge.ports if bridge else EditorBridge.DEFAULT_PORTS.copy())

    @app.get("/help/<path:filename>")
    def help_page(filename):
        with _HELP_LOCK:
            directory = _help_root()
        target = directory / filename
        if target.suffix not in _HELP_TYPES or not target.resolve().is_relative_to(directory):
            abort(404)
        response = send_from_directory(
            directory, filename, mimetype=_HELP_TYPES[target.suffix])
        response.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'self'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.context_processor
    def translations():
        # Render the saved palette before the first paint, even while loading Plotly.
        theme = "dark" if request.cookies.get(
            THEME_COOKIE) == "dark" else "light"
        return {"lang": language(), "theme": theme, "messages": {
            key: pair for key, pair in messages().items()
            if key.startswith(("ui.", "editor.", "viewer.", "mechanism."))
        }}

    @app.before_request
    def set_language():
        g.language_token = current_language.set(
            request.cookies.get(COOKIE, DEFAULT))

    @app.before_request
    def check_origin():
        if request.path.startswith("/api/"):
            origin = request.headers.get("Origin")
            site = request.headers.get("Sec-Fetch-Site", "none")
            if site not in ("none", "same-origin") or (origin and urlsplit(origin).netloc != request.host):
                return {"error": tr("app.origin")}, 403

    @app.teardown_request
    def reset_language(_error):
        token = g.pop("language_token", None)
        if token is not None:
            current_language.reset(token)

    @app.errorhandler(413)
    def too_large(_error):
        return {"error": tr("app.tooLarge")}, 413

    return app


def _block_help_path(block: dict) -> str:
    """Match the class folders and block type used by bin/block_reference.py."""
    folders = block["modelicaClass"].split(".")[1:-1]
    return "/".join(("/help/documents/reference/blocks", *folders, block["type"] + ".html"))


EDITOR_CATALOG = [{**block, "helpPath": _block_help_path(block)}
                  for block in (*CATALOG, PORT, SUBSYSTEM)]


def _load_example(name: str) -> dict:
    """Resolve a bundled project's libraries before inserting it into the editor."""
    path = HERE / "examples" / name
    diagram = load_diagram(path) if path.is_dir() else json.loads(
        path.with_suffix(".json").read_bytes())
    return validate_diagram(diagram)


def create_app(root: Path | ProjectStore = DEFAULT_ROOT, viewer_port: int = 5001,
               *, mechanism_port: int = 5002, bridge: EditorBridge | None = None,
               initial_project: str | None = None) -> Flask:
    desktop = isinstance(root, DesktopProjectStore)
    if not desktop:
        build_frontend()
    app = _local_app("editor", root, bridge)
    app.jinja_env.globals["ports"].update(
        viewer=viewer_port, mechanism=mechanism_port)
    app.register_blueprint(create_projects_blueprint(root, bridge=bridge))
    app.register_blueprint(create_editor_blueprint(bridge))
    # The gallery uses the registration order within each domain.
    app.jinja_env.policies["json.dumps_kwargs"] = {"sort_keys": False}
    examples = {
        name: {
            "domain": domain,
            "hasScreenshot": (HERE / "static" / "examples" / f"{name}.png").is_file(),
            "diagram": _load_example(name),
        }
        for name, domain in (
            ("rlc", "electrical"), ("boost",
                                    "electrical"), ("three_phase_inverter", "electrical"),
            ("llc", "electrical"), ("thyristor_ac_dc", "electrical"),
            ("stepper_motor_control", "electrical"), ("battery_pack", "electrical"),
            ("pmsm_speed_control", "threePhase"),
            ("bldc_speed_control", "threePhase"),
            ("induction_motor_speed_control", "threePhase"),
            ("three_phase_matrix_converter", "threePhase"),
            ("ieee_39_bus", "threePhase"),
            ("train", "threePhase"),
            ("cooling", "thermal"), ("heatsink", "thermal"),
            ("mass_spring", "translational"), ("torsional_spring", "rotational"),
            ("eps", "rotational"), ("torque_converter", "rotational"),
            ("torsen_4wd", "rotational"),
            ("box_drop", "multibody"), ("double_pendulum",
                                        "multibody"), ("four_bar", "multibody"),
            ("multicopter", "multibody"), ("fighter", "multibody"),
            ("hybrid_car", "multibody"), ("nurburgring", "multibody"),
            ("rotary_inverted_pendulum",
             "multibody"), ("humanoid_walking", "multibody"),
            ("pick_and_place", "multibody"), ("flexible_beam",
                                              "multibody"), ("elevator", "multibody"),
            ("hydraulic_lift", "isothermalLiquid"), ("hydraulic_brake", "isothermalLiquid"),
            ("excavator", "isothermalLiquid"),
            ("liquid_warming", "thermalLiquid"), ("centrifugal_governor", "thermalLiquid"),
            ("water_boiling", "twoPhaseFluid"), ("ground_source_heat_pump", "twoPhaseFluid"),
            ("thermal_power", "twoPhaseFluid"),
            ("ev_thermal_management", "gas"),
        )
    }

    @app.get("/")
    def index():
        page = render_template("index.html", config={
            "catalog": EDITOR_CATALOG, "keywords": sorted(KEYWORDS),
            "twoPhaseFluids": fluid_options(),
            "isothermalLiquidFluids": isothermal_liquid_properties.fluid_options(),
            "thermalLiquidFluids": thermal_liquid_properties.fluid_options(),
            "gasDefaults": gas_properties.defaults(),
            "examples": examples, "settings": DEFAULT_SETTINGS, "maxBytes": MAX_DIAGRAM_BYTES,
            "desktop": desktop, "initialProject": initial_project,
            "projectHome": root.home if isinstance(root, ProjectStore) and not desktop else "",
        })
        # The catalogue and examples precede the editor module in the HTML.
        # Keep this first transfer small on forwarded development ports.
        response = app.make_response(page)
        if request.accept_encodings.best_match(["gzip", "identity"]) == "gzip":
            response.set_data(gzip.compress(
                response.get_data(), compresslevel=1, mtime=0))
            response.content_encoding = "gzip"
        response.vary.add("Accept-Encoding")
        response.vary.add("Cookie")
        return response

    @app.get("/api/cpp/libraries")
    def cpp_libraries():
        return {"warning": library_warning()}, 200, {"Cache-Control": "no-store"}

    @app.post("/api/isothermal-liquid/properties")
    def isothermal_liquid_preview():
        try:
            data = check_fields(request.get_json(silent=True), {
                                "config", "pressure"}, tr("server.settings"))
            fluid = isothermal_liquid_properties.get_fluid(data["config"])
            return fluid.preview(data["pressure"])
        except ValueError as error:
            return {"error": str(error)}, 400

    @app.post("/api/thermal-liquid/properties")
    def thermal_liquid_preview():
        try:
            data = check_fields(request.get_json(silent=True), {"fluid", "temperature"},
                                tr("server.settings"), optional={"concentration", "basis"})
            if "concentration" in data:
                check_number(data["concentration"], tr(
                    "server.thermalLiquidFraction"))
            if data["fluid"] == "ConstantWater":
                raise ValueError(tr("server.thermalLiquidFluid"))
            fluid = thermal_liquid_properties.get_fluid(
                data["fluid"], data.get("concentration"), data.get("basis", "mass"))
            return fluid.properties(data["temperature"])
        except ValueError as error:
            return {"error": str(error)}, 400

    @app.post("/api/gas/preview")
    def gas_preview():
        try:
            data = check_fields(request.get_json(silent=True), {"config", "temperature", "pressure"},
                                tr("server.settings"))
            fluid = gas_properties.get_fluid(data["config"])
            return fluid.preview(data["temperature"], data["pressure"])
        except ValueError as error:
            return {"error": str(error)}, 400

    @app.post("/api/validate")
    def validate():
        try:
            return validate_diagram(request.get_json(silent=True))
        except ValueError as error:
            return {"error": str(error)}, 400

    return app


def create_viewer_app(root: Path | ProjectStore = DEFAULT_ROOT, *, build: bool = True,
                      bridge: EditorBridge | None = None) -> Flask:
    """Serve simulation results without exposing the editor's write/run routes."""
    import plotly

    if build:
        build_frontend()
    app = _local_app("viewer", root, bridge)
    app.register_blueprint(create_results_blueprint(root, bridge))
    bundle = Path(plotly.__file__).parent / "package_data" / "plotly.min.js"

    @cache
    def compressed_bundle():
        return gzip.compress(bundle.read_bytes(), compresslevel=1, mtime=0)

    @app.get("/")
    def viewer():
        return render_template("viewer.html")

    @app.get("/plotly.min.js")
    def plotly_bundle():
        # Compress the ordinary script transfer once per server. Recovery ranges
        # address the original JS bytes and use the original file's validator.
        if "Range" not in request.headers and request.accept_encodings.best_match(["gzip", "identity"]) == "gzip":
            response = app.response_class(
                compressed_bundle(), mimetype="text/javascript")
            response.content_encoding = "gzip"
            response.add_etag()
            response.cache_control.no_cache = True
            response.make_conditional(request)
        else:
            response = send_file(bundle)
        response.vary.add("Accept-Encoding")
        return response

    return app


def create_mechanism_app(root: Path | ProjectStore = DEFAULT_ROOT, *, build: bool = True,
                         bridge: EditorBridge | None = None) -> Flask:
    """Display saved rigid-body models before and after simulation."""
    if build:
        build_frontend()
    app = _local_app("mechanism", root, bridge)
    app.register_blueprint(create_mechanism_blueprint(root, bridge))
    app.register_blueprint(create_video_blueprint())

    @app.get("/")
    def mechanism():
        return render_template("mechanism.html")

    return app


def _startup_project(root: Path | None, project: Path | None) -> tuple[ProjectStore, str | None]:
    if project is None:
        return ProjectStore(root or DEFAULT_ROOT), None
    folder = project.expanduser().resolve(strict=True)
    workspace = (root or DEFAULT_ROOT).resolve()
    if not folder.is_dir():
        raise ValueError(tr("app.openFolder"))
    if folder != workspace and folder.is_relative_to(workspace):
        store = ProjectStore(workspace)
        path = folder.relative_to(workspace).as_posix()
    elif root is not None and folder != workspace:
        raise ValueError(tr("app.outsideRoot", root=workspace))
    else:
        store = ProjectStore(folder, root_is_project=True)
        path = store.home
    # Validate before starting any servers. Each tab then opens the latest
    # saved revision via the same endpoint as File > Open.
    store.load(path)
    return store, path


def main():
    parser = argparse.ArgumentParser(description="Python Modelica")
    parser.add_argument("project", type=Path, nargs="?",
                        help=tr("app.openFolder"))
    parser.add_argument("--root", type=Path, help=tr("app.root"))
    parser.add_argument(
        "--host", default=os.getenv("PYTHON_MODELICA_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--viewer-port", type=int, default=5001)
    parser.add_argument("--mechanism-port", type=int, default=5002)
    args = parser.parse_args()
    if len({args.port, args.viewer_port, args.mechanism_port}) != 3:
        parser.error(tr("app.ports"))

    try:
        store, initial_project = _startup_project(args.root, args.project)
    except FileNotFoundError as error:
        parser.error(f"{tr('server.folderMissing')} {error}")
    except (ValueError, OSError, RuntimeError) as error:
        parser.error(str(error))
    bridge = EditorBridge()
    editor = create_app(store, args.viewer_port, mechanism_port=args.mechanism_port, bridge=bridge,
                        initial_project=initial_project)
    viewer = create_viewer_app(store, build=False, bridge=bridge)
    mechanism = create_mechanism_app(store, build=False, bridge=bridge)
    with make_server(args.host, args.port, editor, threaded=True) as main_server, \
            make_server(args.host, args.viewer_port, viewer, threaded=True) as plot_server, \
            make_server(args.host, args.mechanism_port, mechanism, threaded=True) as motion_server:
        bridge.ports.update(editor=main_server.server_port, viewer=plot_server.server_port,
                            mechanism=motion_server.server_port)
        host = "127.0.0.1" if args.host == "0.0.0.0" else args.host
        print(
            f"{tr('app.editor')}   http://{host}:{main_server.server_port}/", flush=True)
        print(
            f"{tr('app.viewer')}   http://{host}:{plot_server.server_port}/", flush=True)
        print(
            f"{tr('mechanism.title')}   http://{host}:{motion_server.server_port}/", flush=True)
        servers = [plot_server, motion_server]
        workers = [Thread(target=server.serve_forever, daemon=True)
                   for server in servers]
        for worker in workers:
            worker.start()
        try:
            main_server.serve_forever()
        finally:
            for server, worker in zip(servers, workers):
                server.shutdown()
                worker.join()
