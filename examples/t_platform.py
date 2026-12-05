"""Generate the Stage 3 T-platform using the public command dispatcher."""

import argparse

from cadstage.api import dispatch
from cadstage.document import Document


def build_platform(doc):
    outline = [(-30, 0), (-8, 0), (-8, -24), (8, -24), (8, 0), (30, 0),
               (30, 16), (-30, 16)]
    top = {"kind": "boundary_plane", "axis": "z", "side": "max"}
    operations = []

    def create(kind, key, name, parameters, inputs=()):
        operations.append({"method": "feature.create",
                           "params": {"type": kind, "id": key, "name": name,
                                      "parameters": parameters, "inputs": list(inputs)}})

    edges = [{"id": f"segment_{i}", "type": "line", "start": a, "end": b}
             for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1]))]
    create("sketch", "outline", "Контур Т-платформы",
           {"plane": "XY", "entities": edges, "constraints": []})
    create("extrude", "base", "Пластина 3 мм", {"depth": 3}, ["outline"])
    owner = "base"
    for label, x in [("left", -20), ("right", 20)]:
        profile = f"{label}_profile"
        pin = f"{label}_pin"
        joined = f"{label}_joined"
        create("sketch_on_face", profile, f"Посадка {label} Ø5 мм",
               {"face": top, "entities": [{"id": "ring", "type": "circle", "center": [x, 8],
                                           "radius": 2.5}], "constraints": []}, ["base"])
        create("extrude", pin, f"Штырь {label}", {"depth": 8}, [profile])
        create("fuse", joined, f"Закрепить штырь {label}", {}, [owner, pin])
        owner = joined
    dispatch(doc, "transaction.apply", {"operations": operations})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part")
    args = parser.parse_args()
    doc = Document()
    build_platform(doc)
    dispatch(doc, "document.save", {"path": args.part})


if __name__ == "__main__":
    main()
