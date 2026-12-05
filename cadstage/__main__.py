import argparse
import json
import os
import sys

from .api import plate_operations, serve
from .document import Document
from .geometry import measure


def main():
    parser = argparse.ArgumentParser(description="Parametric part editor")
    commands = parser.add_subparsers(dest="command", required=True)
    window = commands.add_parser("gui")
    window.add_argument("part", nargs="?")
    for name in ("plate", "measure", "export"):
        command = commands.add_parser(name)
        command.add_argument("part")
        if name == "export":
            command.add_argument("target")
    commands.add_parser("serve")
    args = parser.parse_args()
    try:
        if args.command == "gui":
            from .gui import launch
            return launch(args.part)
        if args.command == "serve":
            # Native OCCT exporters can print to stdout. Reserve the original
            # stream for JSON replies and send native output to stderr.
            with os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8") as protocol:
                os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
                serve(sink=protocol)
            return 0
        doc = Document()
        if args.command == "plate":
            doc.change(plate_operations())
            doc.save(args.part)
        else:
            doc.open(args.part)
            if args.command == "measure":
                print(json.dumps(measure(doc.require_body())))
            else:
                doc.export(args.target)
        return 0
    except (OSError, ValueError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
