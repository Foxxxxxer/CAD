"""The only module that depends on the OCCT bindings supplied by FreeCAD."""

import FreeCAD
import MeshPart
import Part


class ProfileError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def rectangle(p):
    x, y = p["x"], p["y"]
    w, h = p["width"], p["height"]
    vertices = [FreeCAD.Vector(a, b, 0) for a, b in
                [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]]
    return Part.Face(Part.makePolygon(vertices))


def circle(p):
    edge = Part.makeCircle(p["diameter"] / 2, FreeCAD.Vector(p["x"], p["y"], 0))
    return Part.Face(Part.Wire([edge]))


def extrude(p, profile):
    faces = profile.Faces
    if not faces:
        wires = [Part.Wire(group) for group in Part.sortEdges(profile.Edges)]
        if any(not wire.isClosed() for wire in wires):
            raise ProfileError("open_profile", "Контур эскиза не замкнут")
        raise ProfileError("invalid_profile", "Контуры эскиза не образуют допустимую грань")
    return profile.extrude(faces[0].normalAt(0, 0) * p["depth"])


def cut(p, body, profile):
    return body.cut(extrude(p, profile))


def measure(shape):
    bounds = shape.BoundBox
    return {"volume": shape.Volume, "size": [bounds.XLength, bounds.YLength, bounds.ZLength],
            "solids": len(shape.Solids)}


def step(shape, path):
    shape.exportStep(str(path))


def stl(shape, path):
    mesh = MeshPart.meshFromShape(Shape=shape, LinearDeflection=0.01,
                                 AngularDeflection=0.15, Relative=False)
    mesh.write(str(path))


EXPORTERS = {"step": step, "stp": step, "stl": stl}
