import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets

from cadstage.api import plate_operations
from cadstage.document import Document, ModelError
from cadstage.gui import Window

# The geometry adapter initializes FreeCAD before its extension modules.
import Mesh
import Part


def volume(diameter):
    return (60 * 40 - math.pi * diameter**2 / 4) * 3


class PlateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_api_gui_round_trip(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "plate.json"
            step = path.with_suffix(".step")
            stl = path.with_suffix(".stl")
            requests = [
                ("transaction.apply", {"operations": [{"method": method, "params": params}
                                                       for method, params in plate_operations()]}),
                ("document.save", {"path": str(path)}),
                ("exchange.export", {"path": str(step)}),
                ("model.measure", {}),
            ]
            lines = "".join(json.dumps({"id": i, "method": method, "params": params}) + "\n"
                            for i, (method, params) in enumerate(requests))
            result = subprocess.run([sys.executable, "-m", "cadstage", "serve"],
                                    input=lines, capture_output=True, encoding="utf-8",
                                    check=True, timeout=30)
            responses = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertEqual([answer["id"] for answer in responses], list(range(len(requests))))
            self.assertTrue(all("result" in answer for answer in responses), responses)
            self.assertAlmostEqual(responses[-1]["result"]["volume"], volume(5), places=6)

            window = Window()
            self.assertTrue(window.open_part(path))
            window.show()
            self.app.processEvents()
            self.assertFalse(window.view.grab().isNull())
            window.tree.setCurrentItem(window.tree.topLevelItem(2))
            window.findChild(QtWidgets.QDoubleSpinBox, "diameter").setValue(8)
            button = next(button for button in window.findChildren(QtWidgets.QPushButton)
                          if button.text() == "Применить")
            button.click()
            self.assertAlmostEqual(window.doc.body.Volume, volume(8), places=6)
            window.undo.trigger()
            self.assertAlmostEqual(window.doc.body.Volume, volume(5), places=6)
            self.assertTrue(window.save())
            reopened = Document()
            reopened.open(path)
            self.assertAlmostEqual(reopened.body.Volume, volume(5), places=6)
            reopened.export(step)
            reopened.export(stl)
            window.close()

            body = Part.read(str(step))
            mesh = Mesh.Mesh(str(stl))
            self.assertAlmostEqual(body.Volume, volume(5), places=6)
            self.assertTrue(mesh.isSolid())
            self.assertAlmostEqual(abs(mesh.Volume), volume(5), delta=0.25)
            for shape in (body, mesh):
                bounds = shape.BoundBox
                for actual, expected in zip((bounds.XLength, bounds.YLength, bounds.ZLength),
                                            (60, 40, 3)):
                    self.assertAlmostEqual(actual, expected, delta=0.01)

    def test_failed_edit_preserves_revision_and_shape(self):
        doc = Document()
        doc.change(plate_operations())
        before = doc.revision
        with self.assertRaises(ModelError):
            doc.change([("feature.update", {"id": "hole", "parameters": {"x": 500}})])
        self.assertEqual(doc.revision, before)
        self.assertAlmostEqual(doc.body.Volume, volume(5), places=6)
