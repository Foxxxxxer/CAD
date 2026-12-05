import math
import unittest

import FreeCAD

from cadworkbench.api import dispatch


class WorkbenchApiTest(unittest.TestCase):
    def test_platform_is_editable_as_native_part_design_objects(self):
        doc = FreeCAD.newDocument("WorkbenchRegression")
        try:
            ids = dispatch(doc, "example.t_platform")
            body, base, sketch = (doc.getObject(ids[key]) for key in ("body", "base", "pin_sketch"))
            self.assertEqual(body.TypeId, "PartDesign::Body")
            self.assertEqual(base.TypeId, "PartDesign::Pad")
            self.assertEqual(sketch.TypeId, "Sketcher::SketchObject")
            before = dispatch(doc, "model.measure", {"object_id": ids["body"]})
            self.assertAlmostEqual(before["volume"], 1344 * 3 + 2 * math.pi * 2.5**2 * 8)

            base.Length = 6  # Same property the native FreeCAD editor changes.
            doc.recompute()
            reported = next(item for item in dispatch(doc, "document.inspect") if item["id"] == base.Name)
            self.assertEqual(reported["parameters"]["depth"], 6)
            self.assertAlmostEqual(sketch.Placement.Base.z, 6)

            dispatch(doc, "feature.update", {"object_id": base.Name, "parameters": {"depth": 4}})
            self.assertAlmostEqual(sketch.Placement.Base.z, 4)
            self.assertAlmostEqual(body.Shape.Volume, 1344 * 4 + 2 * math.pi * 2.5**2 * 8)
        finally:
            FreeCAD.closeDocument(doc.Name)
