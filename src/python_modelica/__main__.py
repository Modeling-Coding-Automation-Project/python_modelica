"""Transfer controller logic between project folders and diagram JSON files."""

import argparse

from .i18n import tr
from .projects import RevisionConflict, create_project_from_json, export_controller


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser(
        "export-controller", help=tr("server.exportController"))
    export.add_argument("project", help=tr("server.controllerSource"))
    export.add_argument("json_file", nargs="?",
                        help=tr("server.controllerTarget"))
    create = commands.add_parser(
        "create-project", help=tr("server.createFromJson"))
    create.add_argument("json_file")
    create.add_argument("project")
    args = parser.parse_args()
    try:
        if args.command == "export-controller":
            path = export_controller(args.project, args.json_file)
        else:
            path = create_project_from_json(args.json_file, args.project)
    except FileExistsError as error:
        parser.error(f"{tr('server.projectExists')} {error}")
    except (OSError, ValueError, RevisionConflict) as error:
        parser.error(str(error))
    print(path)


if __name__ == "__main__":
    main()
