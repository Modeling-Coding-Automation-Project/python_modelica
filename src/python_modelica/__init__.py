"""Python Modelica public API. Numerical models do not need the web server."""

__all__ = ["CATALOG", "Editor", "ProjectStore", "RevisionConflict", "SimulationError",
           "compile_project", "create_project_from_json", "export_controller", "run_simulation", "validate_diagram"]


def __getattr__(name):
    if name == "Editor":
        from .editor import Editor
        return Editor
    if name in ("CATALOG", "validate_diagram"):
        from .blocks import electrical
        return getattr(electrical, name)
    if name in ("ProjectStore", "RevisionConflict", "SimulationError", "compile_project",
                "create_project_from_json", "export_controller", "run_simulation"):
        from . import projects
        return getattr(projects, name)
    raise AttributeError(name)
