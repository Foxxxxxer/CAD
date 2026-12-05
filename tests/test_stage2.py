import copy
import math
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtTest, QtWidgets

from cadstage.api import dispatch
from cadstage.document import Document, ModelError
from cadstage.sketch import new_constraint
from cadstage.sketch_gui import SketchDialog


def create_sketch(doc, parameters):
    dispatch(doc, "feature.create", {"id": "sk", "type": "sketch", "parameters": parameters})


def extrude(doc):
    dispatch(doc, "feature.create", {"id": "body", "type": "extrude", "inputs": ["sk"],
                                     "parameters": {"depth": 3}})


class SketchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_mouse_rectangle_dimensions_and_conflict(self):
        dialog = SketchDialog(None)
        dialog.show()
        self.app.processEvents()
        dialog.tool.setCurrentIndex(dialog.tool.findData("rectangle"))
        for x, y in [(0, 0), (20, 10)]:
            QtTest.QTest.mouseClick(dialog.canvas, QtCore.Qt.MouseButton.LeftButton,
                                    pos=dialog.canvas.screen(x, y).toPoint())
        first, second = [entry["id"] for entry in dialog.parameters["entities"][:2]]
        dialog.add_entities([], [
            new_constraint("coincident", [{"entity": first, "point": "start"}, {"point": "origin"}]),
            new_constraint("length", [{"entity": first}], 20),
            new_constraint("length", [{"entity": second}], 10),
        ])
        self.assertIn("полностью определён", dialog.status.text())
        self.assertFalse(dialog.canvas.grab().isNull())
        doc = Document()
        create_sketch(doc, dialog.parameters)
        extrude(doc)
        self.assertEqual(dispatch(doc, "sketch.inspect", {"id": "sk"})["degreesOfFreedom"], 0)
        self.assertAlmostEqual(doc.body.Volume, 600)
        resized = copy.deepcopy(dialog.parameters["constraints"])
        resized[-1]["value"] = 12
        dispatch(doc, "feature.update", {"id": "sk", "parameters": {"constraints": resized}})
        self.assertAlmostEqual(doc.body.Volume, 720, places=5)

        resized.append(new_constraint("length", [{"entity": second}], 14))
        with self.assertRaises(ModelError) as error:
            dispatch(doc, "feature.update", {"id": "sk", "parameters": {"constraints": resized}})
        self.assertEqual(error.exception.details["code"], "constraint_conflict")
        self.assertAlmostEqual(doc.body.Volume, 720, places=5)
        dialog.close()

    def test_open_profile_diagnostic(self):
        doc = Document()
        create_sketch(doc, {"plane": "XY", "entities": [
            {"id": "l", "type": "line", "start": [0, 0], "end": [5, 6]},
        ], "constraints": []})
        with self.assertRaises(ModelError) as error:
            extrude(doc)
        self.assertEqual(error.exception.details["code"], "open_profile")

    def test_arc_outline_and_plane(self):
        doc = Document()
        create_sketch(doc, {"plane": "YZ", "entities": [
            {"id": "a", "type": "arc", "start": [5, 0], "through": [0, 5], "end": [-5, 0]},
            {"id": "l", "type": "line", "start": [-5, 0], "end": [5, 0]},
        ], "constraints": []})
        extrude(doc)
        bounds = doc.body.BoundBox
        self.assertAlmostEqual(bounds.XMin, 0)
        self.assertAlmostEqual(bounds.XLength, 3)
        self.assertAlmostEqual(bounds.YLength, 10)
        self.assertAlmostEqual(bounds.ZLength, 5)

    def test_nested_circles(self):
        doc = Document()
        create_sketch(doc, {"plane": "XY", "entities": [
            {"id": key, "type": "circle", "center": [0, 0], "radius": radius}
            for key, radius in [("outer", 10), ("inner", 3)]
        ], "constraints": [new_constraint("diameter", [{"entity": "inner"}], 8)]})
        extrude(doc)
        self.assertAlmostEqual(doc.body.Volume, 3 * 84 * math.pi)

    def test_polyline_closes_by_snapping_to_first_point(self):
        dialog = SketchDialog(None)
        dialog.show()
        self.app.processEvents()
        dialog.tool.setCurrentIndex(dialog.tool.findData("polyline"))
        for x, y in [(0, 0), (12, 0), (0, 10), (0.4, 0.4)]:
            QtTest.QTest.mouseClick(dialog.canvas, QtCore.Qt.MouseButton.LeftButton,
                                    pos=dialog.canvas.screen(x, y).toPoint())
        self.assertEqual(len(dialog.parameters["entities"]), 3)
        self.assertEqual(len(dialog.parameters["constraints"]), 3)
        doc = Document()
        create_sketch(doc, dialog.parameters)
        extrude(doc)
        self.assertAlmostEqual(doc.body.Volume, 180)
        dialog.close()
