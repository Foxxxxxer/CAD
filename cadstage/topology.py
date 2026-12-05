"""Serializable face and edge references scoped to an input feature."""

from .geometry import FreeCAD, Part, ProfileError


AXES = ("x", "y", "z")


def xyz(vector):
    return [getattr(vector, axis) for axis in AXES]


def rounded(values):
    return [round(value, 7) for value in values]


def vector_key(vector):
    return rounded(xyz(vector))


def limits(shape, axis):
    bounds = shape.BoundBox
    return getattr(bounds, axis.upper() + "Min"), getattr(bounds, axis.upper() + "Max")


def planar_faces(shape):
    return [face for face in shape.Faces if isinstance(face.Surface, Part.Plane)]


def boundary_faces(shape, axis, side):
    target = limits(shape, axis)[0 if side == "min" else 1]
    sign = -1 if side == "min" else 1
    return [face for face in planar_faces(shape)
            if abs(getattr(face.normalAt(0, 0), axis) - sign) < 1e-8
            and abs(getattr(face.CenterOfMass, axis) - target) < 1e-7]


def face_signature(face):
    return {"kind": "plane", "normal": vector_key(face.normalAt(0, 0)),
            "center": vector_key(face.CenterOfMass), "area": round(face.Area, 7),
            "bounds": rounded([value for axis in AXES for value in limits(face, axis)])}


def edge_signature(edge):
    first, last = edge.FirstParameter, edge.LastParameter
    samples = [vector_key(edge.valueAt(first + (last - first) * t)) for t in (0, 0.25, 0.5, 0.75, 1)]
    return {"kind": "edge", "curve": type(edge.Curve).__name__, "length": round(edge.Length, 7),
            "center": vector_key(edge.CenterOfMass),
            "bounds": rounded([value for axis in AXES for value in limits(edge, axis)]),
            "ends": sorted([samples[0], samples[-1]]) if not edge.isClosed() else [],
            "samples": sorted(samples) if not edge.isClosed() else []}


def resolve(shape, reference):
    if not isinstance(reference, dict):
        raise ProfileError("invalid_reference", "Ожидалась ссылка на элемент геометрии")
    kind = reference.get("kind")
    if kind == "boundary_plane":
        axis, side = reference.get("axis"), reference.get("side")
        if axis not in AXES or side not in ("min", "max"):
            raise ProfileError("invalid_reference", "Укажи ось и сторону граничной плоскости")
        matches = boundary_faces(shape, axis, side)
    elif kind == "plane":
        matches = [face for face in planar_faces(shape) if face_signature(face) == reference]
    elif kind == "edge":
        matches = [edge for edge in shape.Edges if edge_signature(edge) == reference]
    else:
        raise ProfileError("invalid_reference", "Неизвестный тип ссылки")
    if not matches:
        raise ProfileError("missing_reference", "Выбранный элемент геометрии больше не найден")
    if len(matches) != 1:
        raise ProfileError("ambiguous_reference", "Выбранному элементу соответствуют несколько кандидатов")
    return matches[0]


def choices(shape, role):
    if role == "face":
        for index, face in enumerate(planar_faces(shape), 1):
            reference = face_signature(face)
            label = f"Грань {index} · центр {tuple(reference['center'])}"
            for axis in AXES:
                for side in ("min", "max"):
                    boundary = boundary_faces(shape, axis, side)
                    if len(boundary) == 1 and face.isSame(boundary[0]):
                        reference = {"kind": "boundary_plane", "axis": axis, "side": side}
                        label += f" · {axis.upper()} {side}"
            yield label, reference, face
    elif role == "edge":
        for index, edge in enumerate(shape.Edges, 1):
            reference = edge_signature(edge)
            center = tuple(reference["center"])
            yield f"Ребро {index} · {edge.Length:.3f} мм · центр {center}", reference, edge


def face_placement(shape, reference):
    face = resolve(shape, reference)
    if not isinstance(face, Part.Face):
        raise ProfileError("invalid_reference", "Для эскиза нужна плоская грань")
    normal = face.normalAt(0, 0)
    x = FreeCAD.Vector(1, 0, 0)
    if abs(normal.dot(x)) > 0.99:
        x = FreeCAD.Vector(0, 1, 0)
    x = x - normal * x.dot(normal)
    y = normal.cross(x)
    rotation = FreeCAD.Rotation(x, y, normal, "ZXY")
    # The origin follows the supporting plane while remaining fixed in its local XY axes.
    return FreeCAD.Placement(normal * face.CenterOfMass.dot(normal), rotation)
