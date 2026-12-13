import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from app.pipeline import process
from app.visualize import annotate
from shared.classes import CLASSES
from test_inputs import bundle, photo


class FakeDetector:
    def __init__(self):
        self.calls = []

    def predict(self, image, confidence):
        self.calls.append(confidence)
        if len(self.calls) == 1:
            return [dict(class_id=4, class_name="Pothole", confidence=.9, bbox=[8, 8, 45, 50])]
        return []


class PipelineTests(unittest.TestCase):
    def test_collection(self):
        source = bundle({"a/двор.png": photo(), "bad.jpg": b"bad", "b/двор.png": photo()})
        with TemporaryDirectory() as temp:
            root = Path(temp)
            progress = []
            detector = FakeDetector()
            run = process(source, detector, .32, lambda i, n: progress.append((i, n)), root)
            self.addCleanup(run.previews.cleanup)
            self.assertEqual(progress, [(1, 3), (2, 3), (3, 3)])
            self.assertEqual(detector.calls, [.32, .32])
            self.assertEqual(len(run.errors), 1)
            first, second = run.results
            self.assertNotEqual(first["output_path"], second["output_path"])
            self.assertEqual(second["detections"], [])
            folder = (root / first["output_path"]).parent
            self.assertEqual(json.loads((folder / "results.json").read_text("utf-8")), run.results)
            self.assertEqual(len(list(Path(run.previews.name).glob("thumb-*.jpg"))), 2)
            run.previews.cleanup()
            self.assertTrue((root / first["output_path"]).is_file())

    def test_colors(self):
        for key, defect in CLASSES.items():
            img = Image.new("RGB", (120, 70))
            annotate(img, [dict(class_id=key, bbox=[5, 6, 40, 50])])
            self.assertEqual(img.getpixel((5, 6)), Image.new("RGB", (1, 1), defect.color).getpixel((0, 0)))
