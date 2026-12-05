"""Application commands shared by the workbench and Python clients."""

from numbers import Real

import FreeCAD as App
import Part
import Sketcher


OUTLINE = [(-30, 0), (-8, 0), (-8, -24), (8, -24), (8, 0), (30, 0), (30, 16), (-30, 16)]


def _validate_depth(depth):
    if isinstance(depth, bool) or not isinstance(depth, Real) or not 0 < depth <= 1e6:
        raise ValueError("Толщина должна быть положительным числом в миллиметрах")


def _validate_result(doc, feature):
    doc.recompute()
    shape = feature.Shape
    if "Invalid" in feature.State or shape.isNull() or not shape.isValid() or len(shape.Solids) != 1:
        raise ValueError("FreeCAD не смог построить одно корректное тело")


def _outline_sketch(body):
    sketch = body.newObject("Sketcher::SketchObject", "PlatformOutline")
    sketch.Label = "Контур Т-платформы"
    points = [App.Vector(x, y, 0) for x, y in OUTLINE]
    sketch.addGeometry([Part.LineSegment(a, b) for a, b in zip(points, points[1:] + points[:1])],
                       False)
    sketch.addConstraint([Sketcher.Constraint("Block", index) for index in range(len(points))])
    return sketch


def create_platform(doc, depth=3):
    """Build a native, editable Part Design body and return its object names."""
    _validate_depth(depth)
    doc.openTransaction("CAD: создать Т-платформу")
    try:
        body = doc.addObject("PartDesign::Body", "Platform")
        body.Label = "Т-платформа"
        outline = _outline_sketch(body)
        base = body.newObject("PartDesign::Pad", "PlatformBase")
        base.Label = "Пластина"
        base.Profile = outline
        base.Length = depth
        _validate_result(doc, base)
        pins = body.newObject("Sketcher::SketchObject", "PinCenters")
        pins.Label = "Два штыря Ø5"
        pins.setExpression("Placement.Base.z", f"{base.Name}.Length")
        for index, x in enumerate((-20, 20)):
            pins.addGeometry(Part.Circle(App.Vector(x, 8, 0), App.Vector(0, 0, 1), 2.5), False)
            pins.addConstraint(Sketcher.Constraint("DistanceX", index, 3, x))
            pins.addConstraint(Sketcher.Constraint("DistanceY", index, 3, 8.0))
            pins.addConstraint(Sketcher.Constraint("Diameter", index, 5.0))
        pin_pad = body.newObject("PartDesign::Pad", "PlatformPins")
        pin_pad.Label = "Штыри"
        pin_pad.Profile = pins
        pin_pad.Length = 8
        _validate_result(doc, pin_pad)
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise
    if App.GuiUp:
        for item in (outline, base, pins):
            item.Visibility = False
        pin_pad.Visibility = True
    return {"body": body.Name, "base": base.Name, "pins": pin_pad.Name, "pin_sketch": pins.Name}


def update_feature(doc, object_id, parameters):
    obj = doc.getObject(object_id)
    if obj is None or obj.TypeId != "PartDesign::Pad" or parameters.keys() != {"depth"}:
        raise ValueError("Ожидалось выдавливание Part Design и параметр depth")
    depth = parameters["depth"]
    _validate_depth(depth)
    doc.openTransaction("CAD: изменить глубину")
    try:
        obj.Length = depth
        body = obj.getParentGeoFeatureGroup()
        _validate_result(doc, body.Tip if body and body.Tip else obj)
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        doc.recompute()
        raise
    return {"id": obj.Name, "parameters": {"depth": obj.Length.Value}}


def inspect_document(doc):
    return [{"id": obj.Name, "label": obj.Label, "type": obj.TypeId,
             "parameters": {"depth": obj.Length.Value} if obj.TypeId == "PartDesign::Pad" else {}}
            for obj in doc.Objects]


def measure(doc, object_id):
    obj = doc.getObject(object_id)
    if obj is None or not hasattr(obj, "Shape") or obj.Shape.isNull():
        raise ValueError("У объекта нет геометрии")
    bounds = obj.Shape.BoundBox
    return {"volume": obj.Shape.Volume, "size": [bounds.XLength, bounds.YLength, bounds.ZLength],
            "solids": len(obj.Shape.Solids)}


METHODS = {"document.inspect": inspect_document, "feature.update": update_feature,
           "model.measure": measure, "example.t_platform": create_platform}


def dispatch(doc, method, params=None):
    """Execute a named operation on a native FreeCAD document."""
    if method == "capabilities.list":
        return {"units": {"length": "mm", "volume": "mm³"}, "methods": sorted(METHODS)}
    if method not in METHODS:
        raise ValueError(f"Неизвестная команда: {method}")
    return METHODS[method](doc, **(params or {}))
