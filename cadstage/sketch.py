"""Planar geometry and constraint solving through the FreeCAD Sketcher bindings."""

import math
from uuid import uuid4

from .geometry import FreeCAD, Part
from .topology import face_placement

import Sketcher


PLANES = {
    "XY": FreeCAD.Rotation(),
    "XZ": FreeCAD.Rotation(FreeCAD.Vector(1, 0, 0), 90),
    "YZ": FreeCAD.Rotation(FreeCAD.Vector(1, 1, 1), 120),
}
POINTS = {"line": ("start", "end"), "arc": ("start", "end", "center"),
          "circle": ("center",)}
POINT_INDEX = {"start": 1, "end": 2, "center": 3}

# UI and protocol share the same signatures. E is a curve and P is a vertex.
CONSTRAINTS = {
    "coincident": ("Coincident", "PP", False, "Совпадение"),
    "horizontal": ("Horizontal", "E", False, "Горизонталь"),
    "vertical": ("Vertical", "E", False, "Вертикаль"),
    "parallel": ("Parallel", "EE", False, "Параллельность"),
    "perpendicular": ("Perpendicular", "EE", False, "Перпендикулярность"),
    "tangent": ("Tangent", "EE", False, "Касание"),
    "length": ("Distance", "E", True, "Длина отрезка"),
    "distance": ("Distance", "PP", True, "Расстояние"),
    "horizontal_distance": ("DistanceX", "PP", True, "Расстояние X"),
    "vertical_distance": ("DistanceY", "PP", True, "Расстояние Y"),
    "angle": ("Angle", "EE", True, "Угол между отрезками"),
    "radius": ("Radius", "E", True, "Радиус"),
    "diameter": ("Diameter", "E", True, "Диаметр"),
    "fixed": ("Block", "E", False, "Зафиксировать"),
}
LINE_ONLY = {"horizontal", "vertical", "parallel", "perpendicular", "length", "angle"}


class SketchError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def number(value):
    if type(value) not in (int, float) or not -1e9 <= value <= 1e9:
        raise ValueError("Ожидалось конечное число")
    return value


def vector(point):
    if len(point) != 2:
        raise ValueError("Ожидалась точка (x, y)")
    return FreeCAD.Vector(number(point[0]), number(point[1]), 0)


def make_curve(entity):
    kind = entity["type"]
    if kind == "line":
        return Part.LineSegment(vector(entity["start"]), vector(entity["end"]))
    if kind == "arc":
        return Part.Arc(vector(entity["start"]), vector(entity["through"]), vector(entity["end"]))
    if kind == "circle":
        return Part.Circle(vector(entity["center"]), FreeCAD.Vector(0, 0, 1),
                           number(entity["radius"]))
    raise ValueError(f"Неизвестный тип кривой: {kind}")


def make_constraint(item, entities, indices):
    kind = item["type"]
    native_name, signature, has_value, _ = CONSTRAINTS[kind]
    refs = item["refs"]
    if len(refs) != len(signature):
        raise ValueError("Неверное число ссылок ограничения")
    args = []
    for ref, selection in zip(refs, signature):
        entity_id = ref.get("entity")
        point = ref.get("point")
        if selection == "P" and ref == {"point": "origin"}:
            args.extend((-1, 1))
            continue
        index = indices[entity_id]
        entity_kind = entities[index]["type"]
        if kind in LINE_ONLY and entity_kind != "line":
            raise ValueError("Ограничение требует отрезок")
        if kind in ("diameter", "radius") and entity_kind not in ("arc", "circle"):
            raise ValueError("Размер требует дугу или окружность")
        args.append(index)
        if selection == "P":
            if point not in POINTS[entity_kind]:
                raise ValueError("Эта точка отсутствует у выбранной кривой")
            args.append(POINT_INDEX[point])
        elif point is not None:
            raise ValueError("Ограничение требует целую кривую")
    if has_value:
        value = number(item["value"])
        if kind not in ("horizontal_distance", "vertical_distance", "angle") and value <= 0:
            raise ValueError("Размер должен быть положительным")
        args.append(math.radians(value) if kind == "angle" else float(value))
    return Sketcher.Constraint(native_name, *args)


def solve(parameters):
    """Return solved edges in sketch coordinates and remaining degrees of freedom."""
    doc = FreeCAD.newDocument("CadSketchSolve")
    try:
        sketch = doc.addObject("Sketcher::SketchObject", "Sketch")
        entities = parameters["entities"]
        indices = {}
        curves = []
        for index, entity in enumerate(entities):
            key = entity["id"]
            if not isinstance(key, str) or not key or key in indices:
                raise ValueError("Кривым нужны уникальные идентификаторы")
            indices[key] = index
            curves.append(make_curve(entity))
        if not curves:
            raise SketchError("empty_sketch", "Добавь хотя бы одну кривую")
        sketch.addGeometry(curves, False)
        constraint_ids = set()
        constraints = []
        for item in parameters["constraints"]:
            key = item["id"]
            if not isinstance(key, str) or not key or key in constraint_ids:
                raise ValueError("Ограничениям нужны уникальные идентификаторы")
            constraint_ids.add(key)
            constraints.append(make_constraint(item, entities, indices))
        if constraints:
            sketch.addConstraint(constraints)
        status = sketch.solve()
        if sketch.ConflictingConstraints:
            raise SketchError("constraint_conflict", "Конфликт ограничений эскиза")
        if sketch.RedundantConstraints or sketch.PartiallyRedundantConstraints:
            raise SketchError("constraint_redundant", "Эскиз содержит избыточные ограничения")
        if status != 0:
            raise SketchError("constraint_conflict", "Решатель не смог удовлетворить ограничения")
        edges = [curve.toShape() for curve in sketch.Geometry]
        return edges, sketch.DoF
    finally:
        FreeCAD.closeDocument(doc.Name)


def profile(edges):
    wires = [Part.Wire(group) for group in Part.sortEdges(edges)]
    if not all(wire.isClosed() for wire in wires):
        return Part.makeCompound(edges), "open_profile"
    try:
        shape = Part.makeFace(wires, "Part::FaceMakerBullseye")
        if shape.isNull() or not shape.isValid():
            return Part.makeCompound(edges), "invalid_profile"
        faces = shape.Faces
        for face in faces:
            if face.normalAt(0, 0).z < 0:
                face.reverse()
        return (faces[0] if len(faces) == 1 else Part.makeCompound(faces)), None
    except (RuntimeError, ValueError):
        return Part.makeCompound(edges), "invalid_profile"


def build(parameters):
    return build_on_plane(parameters, FreeCAD.Placement(FreeCAD.Vector(), PLANES[parameters["plane"]]))


def build_on_face(parameters, body):
    return build_on_plane(parameters, face_placement(body, parameters["face"]))


def build_on_plane(parameters, placement):
    edges, _ = solve(parameters)
    shape, _ = profile(edges)
    shape.Placement = placement.multiply(shape.Placement)
    return shape


def new_constraint(kind, refs, value=None):
    item = {"id": uuid4().hex, "type": kind, "refs": refs}
    if value is not None:
        item["value"] = value
    return item
