import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from model.inference import get_detector
from shared.classes import CLASSES, validate_classes


class InferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detector = get_detector()

    def test_validate(self):
        self.assertIs(self.detector, get_detector())
        validate_classes(self.detector.model.names)
        with self.assertRaises(ValueError):
            validate_classes(dict(self.detector.model.names) | {0: "Pothole"})

    def test_negative_and_invalid(self):
        image = Image.new("RGB", (480, 300), "gray")
        self.assertEqual(self.detector.predict(image, 0.25), [])
        with self.assertRaises(ValueError):
            self.detector.predict(None, 0.25)
        with self.assertRaises(ValueError):
            self.detector.predict(image, -1)

    def test_threshold_reaches_model(self):
        image = Image.new("RGB", (900, 600), "#868382")
        draw = ImageDraw.Draw(image)
        draw.ellipse((230, 250, 660, 440), fill="#292827", outline="#555453", width=16)
        model = self.detector.model
        with patch.object(model, "predict", wraps=model.predict) as spy:
            low = self.detector.predict(image, 0.0001)
            high = self.detector.predict(image, 0.99)
        self.assertEqual([c.kwargs["conf"] for c in spy.call_args_list], [0.0001, 0.99])
        self.assertGreater(len(low), len(high))
        for det in low:
            self.assertEqual(det["class_name"], CLASSES[det["class_id"]].name)
            self.assertGreaterEqual(det["confidence"], 0.0001)
            self.assertEqual(len(det["bbox"]), 4)
