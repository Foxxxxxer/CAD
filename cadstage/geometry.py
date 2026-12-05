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


def profile_normal(profile):
    faces = profile.Faces
    if not faces:
        wires = [Part.Wire(group) for group in Part.sortEdges(profile.Edges)]
        if any(not wire.isClosed() for wire in wires):
            raise ProfileError("open_profile", "Контур эскиза не замкнут")
        raise ProfileError("invalid_profile", "Контуры эскиза не образуют допустимую грань")
    return faces[0].normalAt(0, 0)


def extrude(p, profile):
    depth = -p["depth"] if p.get("reverse", False) else p["depth"]
    return profile.extrude(profile_normal(profile) * depth)


def cut(p, body, profile):
    return body.cut(extrude(p, profile))


def projected_limits(shape, normal):
    rotated = shape.copy()
    rotation = FreeCAD.Rotation(normal, FreeCAD.Vector(0, 0, 1))
    rotated.Placement = FreeCAD.Placement(FreeCAD.Vector(), rotation).multiply(rotated.Placement)
    return rotated.BoundBox.ZMin, rotated.BoundBox.ZMax


def extrude_through(p, profile, target):
    normal = profile_normal(profile) * (-1 if p.get("reverse", False) else 1)
    start = profile.Faces[0].CenterOfMass.dot(normal)
    _, far = projected_limits(target, normal)
    if far - start <= 1e-7:
        raise ProfileError("target_behind_profile", "Тело лежит позади плоскости выдавливания")
    return profile.extrude(normal * (far - start))


def cut_through(p, body, profile):
    normal = profile_normal(profile)
    start = profile.Faces[0].CenterOfMass.dot(normal)
    low, high = projected_limits(body, normal)
    margin = max(0.01, (high - low) * 0.001)
    tool = profile.copy()
    tool.translate(normal * (low - margin - start))
    return body.cut(tool.extrude(normal * (high - low + 2 * margin)))


def revolve(p, profile):
    profile_normal(profile)
    angle = p["angle"]
    if angle > 360:
        raise ProfileError("invalid_angle", "Угол вращения должен быть не больше 360°")
    origin = FreeCAD.Vector(p["axis_x"], p["axis_y"], p["axis_z"])
    direction = FreeCAD.Vector(p["dir_x"], p["dir_y"], p["dir_z"])
    if direction.Length < 1e-9:
        raise ProfileError("invalid_axis", "Направление оси должно быть ненулевым")
    return profile.revolve(origin, direction, angle)


def fuse(p, left, right):
    return left.fuse(right).removeSplitter()


def subtract(p, left, right):
    return left.cut(right).removeSplitter()


def intersect(p, left, right):
    return left.common(right).removeSplitter()


def finish_edges(p, body, kind):
    from .topology import resolve

    refs = p["edges"]
    if not refs or any(not isinstance(ref, dict) or ref.get("kind") != "edge" for ref in refs):
        raise ProfileError("invalid_reference", "Выбери одно или несколько рёбер")
    edges = [resolve(body, ref) for ref in refs]
    if any(edge.isSame(previous) for index, edge in enumerate(edges) for previous in edges[:index]):
        raise ProfileError("duplicate_reference", "Каждое ребро можно выбрать только один раз")
    if kind == "fillet":
        return body.makeFillet(p["radius"], edges)
    return body.makeChamfer(p["size"], edges)


def fillet(p, body):
    return finish_edges(p, body, "fillet")


def chamfer(p, body):
    return finish_edges(p, body, "chamfer")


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
