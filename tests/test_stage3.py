import copy
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets

from cadstage.api import dispatch
from cadstage.document import Document, ModelError, build
from cadstage.gui import ElementPicker
from examples.t_platform import build_platform


def add(doc, kind, key, params, *inputs):
    return dispatch(doc, "feature.create", {"type": kind, "id": key,
                                            "parameters": params, "inputs": list(inputs)})


def box(doc, key, x=0, width=20, depth=5):
    add(doc, "rectangle", key + "_profile", {"x": x, "y": 0, "width": width, "height": 10})
    add(doc, "extrude", key, {"depth": depth}, key + "_profile")


class SolidOperationsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_platform_pins_follow_the_top_face_after_save(self):
        doc = Document()
        build_platform(doc)
        base_area = 60 * 16 + 16 * 24
        self.assertAlmostEqual(doc.body.Volume, base_area * 3 + 2 * math.pi * 2.5**2 * 8)
        with TemporaryDirectory() as temp:
            path = Path(temp) / "platform.json"
            doc.save(path)
            doc = Document()
            doc.open(path)
            dispatch(doc, "feature.update", {"id": "base", "parameters": {"depth": 6}})
            self.assertAlmostEqual(doc.body.Volume, base_area * 6 + 2 * math.pi * 2.5**2 * 8)
            self.assertEqual(len(doc.body.Solids), 1)
            for name, x in [("left", -20), ("right", 20)]:
                pin = doc.results[f"{name}_pin"][1]
                self.assertAlmostEqual(pin.BoundBox.ZMin, 6)
                self.assertAlmostEqual(pin.BoundBox.ZMax, 14)
                self.assertAlmostEqual(pin.BoundBox.XLength, 5)
                self.assertAlmostEqual(pin.CenterOfMass.x, x)

    def test_blind_and_through_from_top_face(self):
        doc = Document()
        box(doc, "base")
        add(doc, "sketch_on_face", "hole", {
            "face": {"kind": "boundary_plane", "axis": "z", "side": "max"},
            "entities": [{"id": "circle", "type": "circle", "center": [10, 5], "radius": 2}],
            "constraints": []}, "base")
        add(doc, "cut", "blind", {"depth": 2, "reverse": True}, "base", "hole")
        self.assertAlmostEqual(doc.body.Volume, 1000 - 8 * math.pi)
        add(doc, "cut_through", "hole_through", {}, "base", "hole")
        self.assertAlmostEqual(doc.body.Volume, 1000 - 20 * math.pi)
        add(doc, "extrude_through", "plug", {"reverse": True}, "hole", "base")
        self.assertAlmostEqual(doc.body.BoundBox.ZMin, 0)
        self.assertAlmostEqual(doc.body.Volume, 20 * math.pi)

    def test_revolve_and_booleans(self):
        doc = Document()
        add(doc, "rectangle", "section", {"x": 2, "y": 0, "width": 1, "height": 4})
        add(doc, "revolve", "ring", {"angle": 360}, "section")
        self.assertAlmostEqual(doc.body.Volume, 20 * math.pi)
        box(doc, "left")
        box(doc, "right", x=10)
        for operation, volume in [("fuse", 1500), ("intersect", 500), ("subtract", 500)]:
            add(doc, operation, operation, {}, "left", "right")
            self.assertAlmostEqual(doc.body.Volume, volume)

    def test_edge_picker_and_finishes(self):
        doc = Document()
        box(doc, "base")
        body = doc.require_body()
        picker = ElementPicker(None, body, "edge")
        picker.show()
        self.app.processEvents()
        picker.items.setCurrentRow(0)
        reference = picker.selected()[0][1]
        self.assertFalse(picker.view.grab().isNull())
        self.assertEqual(reference, dispatch(doc, "geometry.elements", {"id": "base", "kind": "edge"})[0]["reference"])
        add(doc, "fillet", "round", {"radius": 1, "edges": [reference]}, "base")
        self.assertLess(doc.body.Volume, body.Volume)
        add(doc, "chamfer", "bevel", {"size": 1, "edges": [reference]}, "base")
        self.assertLess(doc.body.Volume, body.Volume)
        invalid = dict(reference, length=12345)
        with self.assertRaises(ModelError) as error:
            add(doc, "fillet", "bad", {"radius": 1, "edges": [invalid]}, "base")
        self.assertEqual(error.exception.details["code"], "missing_reference")
        picker.close()

    def test_chamfer_stays_on_first_hole_when_second_changes(self):
        doc = Document()
        box(doc, "base", width=30)
        add(doc, "circle", "first", {"x": 8, "y": 5, "diameter": 4})
        add(doc, "circle", "second", {"x": 22, "y": 5, "diameter": 3})
        add(doc, "cut_through", "cut_first", {}, "base", "first")
        add(doc, "cut_through", "cut_second", {}, "cut_first", "second")
        elements = dispatch(doc, "geometry.elements", {"id": "cut_second", "kind": "edge"})
        reference = next(item["reference"] for item in elements
                         if item["reference"]["curve"] == "Circle"
                         and item["reference"]["center"] == [8, 5, 5])
        add(doc, "chamfer", "bevel", {"size": 0.5, "edges": [reference]}, "cut_second")
        first_chamfer_volume = doc.body.Volume
        dispatch(doc, "feature.update", {"id": "second", "parameters": {"diameter": 5}})
        self.assertAlmostEqual(doc.body.Volume, first_chamfer_volume - 20 * math.pi)
        deleted = copy.deepcopy(doc.data)
        deleted["features"] = [feature for feature in deleted["features"]
                               if feature["id"] not in ("first", "cut_first")]
        next(feature for feature in deleted["features"] if feature["id"] == "cut_second")["inputs"][0] = "base"
        with self.assertRaises(ModelError) as error:
            build(deleted)
        self.assertEqual(error.exception.details["feature"], "bevel")
        self.assertEqual(error.exception.details["code"], "missing_reference")
