import json
import sys

from .document import Document, ModelError, TYPES
from .geometry import EXPORTERS, measure
from . import sketch, topology


PARAMETER_TYPES = {list: "array", str: "string", bool: "boolean", dict: "object"}


def describe_parameters(spec):
    parameters = {}
    for key, rule in spec.parameters.items():
        description = ({"type": PARAMETER_TYPES[rule]} if isinstance(rule, type)
                       else {"type": "number", "positive": rule})
        if key in spec.defaults:
            description["default"] = spec.defaults[key]
        parameters[key] = description
    return parameters


def dispatch(doc, method, args):
    if method == "capabilities.list":
        return {"units": {"length": "mm", "volume": "mm³"},
                "features": {name: {"version": 1, "inputs": spec.inputs, "result": spec.result,
                                    "parameters": describe_parameters(spec)}
                             for name, spec in TYPES.items()},
                "export": sorted(EXPORTERS), "sketch": {"planes": list(sketch.PLANES),
                    "constraints": {name: {"refs": refs, "dimension": has_value}
                                    for name, (_, refs, has_value, _) in sketch.CONSTRAINTS.items()}}}
    if method == "document.open":
        doc.open(args["path"])
    elif method == "document.save":
        doc.save(args["path"])
    elif method == "document.inspect":
        return doc.data
    elif method in ("document.undo", "document.redo"):
        doc.move_history(method == "document.redo")
    elif method in ("feature.create", "feature.update"):
        return {"ids": doc.change([(method, args)], args.get("expectedRevision"))}
    elif method == "transaction.apply":
        operations = [(item["method"], item["params"]) for item in args["operations"]]
        return {"ids": doc.change(operations, args.get("expectedRevision"))}
    elif method == "geometry.query":
        return [{"id": key, "role": role, "faces": len(shape.Faces), "edges": len(shape.Edges)}
                for key, (role, shape) in doc.results.items() if args.get("id", key) == key]
    elif method == "geometry.elements":
        key, kind = args["id"], args["kind"]
        if key not in doc.results or kind not in ("face", "edge"):
            raise ModelError("invalid_selection", "Expected a feature and face or edge selection", key)
        return [{"label": label, "reference": reference}
                for label, reference, _ in topology.choices(doc.results[key][1], kind)]
    elif method == "sketch.inspect":
        feature = next((item for item in doc.data["features"]
                        if item["id"] == args["id"] and item["type"] in ("sketch", "sketch_on_face")), None)
        if feature is None:
            raise ModelError("missing_sketch", "Sketch was not found", args["id"])
        edges, dof = sketch.solve(feature["parameters"])
        _, issue = sketch.profile(edges)
        return {"degreesOfFreedom": dof, "profileIssue": issue,
                "plane": feature["parameters"].get("plane"), "face": feature["parameters"].get("face")}
    elif method == "model.measure":
        return measure(doc.require_body())
    elif method == "model.validate":
        return {"valid": doc.require_body().isValid()}
    elif method == "exchange.export":
        doc.export(args["path"])
    else:
        raise ModelError("unknown_command", f"Unknown command: {method}")
    return {}


def serve(source=sys.stdin, sink=sys.stdout):
    doc = Document()
    for line in source:
        request_id = None
        try:
            request = json.loads(line)
            request_id = request.get("id")
            result = dispatch(doc, request["method"], request.get("params", {}))
            payload = {"result": result}
        except ModelError as error:
            payload = {"error": error.details}
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            payload = {"error": {"code": "invalid_request", "message": str(error)}}
        except (OSError, RuntimeError) as error:
            payload = {"error": {"code": "operation_failed", "message": str(error)}}
        response = {"id": request_id, "revision": doc.revision, **payload}
        print(json.dumps(response, allow_nan=False), file=sink, flush=True)


def plate_operations():
    def create(kind, key, name, parameters, inputs=()):
        return ("feature.create", {"id": key, "type": kind, "name": name,
                                   "parameters": parameters, "inputs": list(inputs)})

    return [
        create("rectangle", "profile", "Прямоугольник", {"x": 0, "y": 0, "width": 60, "height": 40}),
        create("extrude", "plate", "Выдавливание", {"depth": 3}, ["profile"]),
        create("circle", "hole", "Окружность отверстия", {"x": 30, "y": 20, "diameter": 5}),
        create("cut", "cut", "Вырез", {"depth": 3}, ["plate", "hole"]),
    ]
