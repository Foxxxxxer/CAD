import copy
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from . import geometry, sketch


class ModelError(ValueError):
    def __init__(self, code, message, feature=None, parameter=None):
        super().__init__(message)
        self.details = {"code": code, "message": message,
                        "feature": feature, "parameter": parameter}


@dataclass(frozen=True)
class FeatureType:
    build: object
    parameters: dict
    inputs: tuple
    result: str
    defaults: dict = field(default_factory=dict)


TYPES = {
    "rectangle": FeatureType(geometry.rectangle,
                             {"x": False, "y": False, "width": True, "height": True}, (), "profile"),
    "circle": FeatureType(geometry.circle, {"x": False, "y": False, "diameter": True}, (), "profile"),
    "sketch": FeatureType(sketch.build, {"plane": str, "entities": list, "constraints": list}, (), "profile"),
    "sketch_on_face": FeatureType(sketch.build_on_face, {"face": dict, "entities": list,
                                                       "constraints": list}, ("solid",), "profile"),
    "extrude": FeatureType(geometry.extrude, {"depth": True, "reverse": bool}, ("profile",), "solid",
                           {"reverse": False}),
    "extrude_through": FeatureType(geometry.extrude_through, {"reverse": bool}, ("profile", "solid"),
                                   "solid", {"reverse": False}),
    "cut": FeatureType(geometry.cut, {"depth": True, "reverse": bool}, ("solid", "profile"), "solid",
                       {"reverse": False}),
    "cut_through": FeatureType(geometry.cut_through, {}, ("solid", "profile"), "solid"),
    "revolve": FeatureType(geometry.revolve, {"angle": True, "axis_x": False, "axis_y": False,
                                             "axis_z": False, "dir_x": False, "dir_y": False,
                                             "dir_z": False}, ("profile",), "solid",
                           {"axis_x": 0, "axis_y": 0, "axis_z": 0, "dir_x": 0, "dir_y": 1, "dir_z": 0}),
    "fuse": FeatureType(geometry.fuse, {}, ("solid", "solid"), "solid"),
    "subtract": FeatureType(geometry.subtract, {}, ("solid", "solid"), "solid"),
    "intersect": FeatureType(geometry.intersect, {}, ("solid", "solid"), "solid"),
    "fillet": FeatureType(geometry.fillet, {"radius": True, "edges": list}, ("solid",), "solid"),
    "chamfer": FeatureType(geometry.chamfer, {"size": True, "edges": list}, ("solid",), "solid"),
}


def new_part():
    return {"formatVersion": 1, "type": "part", "units": "mm", "id": str(uuid4()), "features": []}


def build(data):
    if (not isinstance(data, dict) or data.get("formatVersion") != 1
            or data.get("type") != "part" or data.get("units") != "mm"
            or not isinstance(data.get("id"), str) or not isinstance(data.get("features"), list)):
        raise ModelError("invalid_document", "Expected a version 1 part in millimetres")
    results = {}
    body = None
    for feature in data["features"]:
        if not isinstance(feature, dict):
            raise ModelError("invalid_feature", "Expected a feature object")
        key = feature.get("id")
        if not isinstance(key, str) or not key or key in results:
            raise ModelError("invalid_id", "Each feature needs a unique non-empty ID")
        kind = feature.get("type")
        spec = TYPES.get(kind) if isinstance(kind, str) else None
        if spec is None or feature.get("version") != 1:
            raise ModelError("unsupported_feature", f"Unsupported feature type or version: {kind}", key)
        if not isinstance(feature.get("name"), str):
            raise ModelError("invalid_feature", "Expected a feature name", key)
        parameters = feature.get("parameters")
        if (not isinstance(parameters, dict)
                or (spec.defaults.keys() | parameters.keys()) != spec.parameters.keys()):
            raise ModelError("invalid_parameters", f"Expected {', '.join(spec.parameters)}", key)
        parameters = {**spec.defaults, **parameters}
        for name, positive in spec.parameters.items():
            value = parameters[name]
            if isinstance(positive, type):
                if not isinstance(value, positive):
                    raise ModelError("invalid_value", f"Expected {positive.__name__}", key, name)
                continue
            if (type(value) not in (int, float) or not -1e9 <= value <= 1e9
                    or (positive and value <= 0)):
                raise ModelError("invalid_value", "Expected a finite dimension in range", key, name)
        inputs = feature.get("inputs")
        if not isinstance(inputs, list) or len(inputs) != len(spec.inputs):
            raise ModelError("invalid_inputs", f"Expected inputs {spec.inputs}", key)
        shapes = []
        for reference, role in zip(inputs, spec.inputs):
            item = results.get(reference) if isinstance(reference, str) else None
            if item is None or item[0] != role:
                raise ModelError("broken_reference", f"{reference!r} must refer to an earlier {role}", key)
            shapes.append(item[1])
        try:
            shape = spec.build(parameters, *shapes)
            if shape.isNull() or not shape.isValid():
                raise ValueError("Invalid shape")
            if spec.result == "solid":
                if len(shape.Solids) != 1 or shape.Volume <= 0:
                    raise ValueError("Expected one solid with positive volume")
                if kind in ("cut", "cut_through", "subtract") and shape.Volume >= shapes[0].Volume:
                    raise ValueError("The cut must remove material")
                body = shape
        except (sketch.SketchError, geometry.ProfileError) as error:
            raise ModelError(error.code, str(error), key) from error
        except Exception as error:
            raise ModelError("build_failed", str(error), key) from error
        results[key] = (spec.result, shape)
    return results, body


def write_document(path, data):
    path = Path(path)
    # Replace on the same filesystem so an interrupted write leaves the old file intact.
    with TemporaryDirectory(dir=path.parent) as temp:
        target = Path(temp) / path.name
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                          encoding="utf-8")
        os.replace(target, path)


class Document:
    def __init__(self):
        self.data = new_part()
        self.results = {}
        self.body = None
        self.revision = 0
        self.history = []
        self.future = []

    def _install(self, data, built):
        self.data = data
        self.results, self.body = built
        self.revision += 1

    def open(self, path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self._install(data, build(data))
        self.history.clear()
        self.future.clear()

    def save(self, path):
        write_document(path, self.data)

    def change(self, operations, expected_revision=None):
        if expected_revision is not None and expected_revision != self.revision:
            raise ModelError("stale_revision", "Document revision has changed")
        data = copy.deepcopy(self.data)
        ids = []
        for command, args in operations:
            features = data["features"]
            if command == "feature.create":
                key = args.get("id", str(uuid4()))
                features.append({"id": key, "name": args.get("name", args["type"]),
                                 "type": args["type"], "version": 1,
                                 "parameters": copy.deepcopy(args["parameters"]),
                                 "inputs": copy.deepcopy(args.get("inputs", []))})
            elif command == "feature.update":
                key = args["id"]
                feature = next((item for item in features if item["id"] == key), None)
                if feature is None:
                    raise ModelError("missing_feature", "Feature was not found", key)
                feature["parameters"].update(copy.deepcopy(args["parameters"]))
            else:
                raise ModelError("unknown_command", f"Cannot apply {command} in a transaction")
            ids.append(key)
        if ids and data != self.data:
            built = build(data)
            self.history.append(self.data)
            self.future.clear()
            self._install(data, built)
        return ids

    def move_history(self, redo=False):
        source, target = (self.future, self.history) if redo else (self.history, self.future)
        if source:
            data = source[-1]
            built = build(data)
            target.append(self.data)
            source.pop()
            self._install(data, built)

    def require_body(self):
        if self.body is None:
            raise ModelError("missing_body", "Build a solid first")
        return self.body

    def export(self, path):
        shape = self.require_body()
        path = Path(path)
        exporter = geometry.EXPORTERS.get(path.suffix.lower().lstrip("."))
        if exporter is None:
            raise ModelError("unsupported_format", "Choose STEP or STL")
        with TemporaryDirectory(dir=path.parent) as temp:
            target = Path(temp) / ("model" + path.suffix.lower())
            exporter(shape, target)
            if not target.is_file() or not target.stat().st_size:
                raise ModelError("export_failed", "The exporter did not produce a file")
            os.replace(target, path)
