from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from app import history
from app.review import ReviewConflict, reviewed_image, revision_status, save_review


class TestReview(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        Image.new("RGB", (100, 100)).save(self.root / "base.png")
        history.init(self.root)
        run, _, lock = history.start(self.root, "Test", 1, .25, {})
        self.addCleanup(lock.close)
        self.image = history.record(self.root, run, 1, "same.jpg", (100, 100), "base.png",
                                    "output.jpg", [dict(class_id=k, confidence=.9-k*.1,
                                                        bbox=[10+k, 12, 30, 50]) for k in range(3)])
        self.original = [dict(box_id=f"{self.image}-{k:06}",
                              prediction_id=f"{self.image}-{k:06}", class_id=k,
                              bbox=[10+k, 12, 30, 50], decision="pending") for k in range(3)]

    def test_roundtrip(self):
        boxes = self.original
        boxes[0]["decision"] = "confirmed"
        boxes[1]["decision"] = "rejected"
        boxes[2]["class_id"] = 4
        boxes.append(dict(box_id="manual", class_id=0, bbox=[55, 60, 110, 75], decision="added"))
        self.assertEqual(save_review(self.root, self.image, 0, boxes, True), 1)
        path, actual = reviewed_image(self.root, self.image)
        self.assertTrue((self.root/path).is_file())
        self.assertEqual(len(actual), 3)
        self.assertEqual([b["class_id"] for b in actual], [0, 4, 0])
        self.assertEqual([b["confidence"] for b in actual], [.9, None, None])
        self.assertEqual(actual[-1]["bbox"], [55,60,99,75])
        self.assertEqual(revision_status(self.root, self.image), "Проверено")
        with self.assertRaises(ReviewConflict):
            save_review(self.root, self.image, 0, boxes, True)
        save_review(self.root, self.image, 1, [], restore=True)
        _, restored = reviewed_image(self.root, self.image)
        self.assertEqual([b["class_id"] for b in restored], [0,1,2])
        self.assertEqual([b["decision"] for b in restored], ["pending"]*3)

    def test_incomplete_cannot_finish(self):
        with self.assertRaisesRegex(ValueError, "всем"):
            save_review(self.root, self.image, 0, self.original, True)
        self.assertIsNone(reviewed_image(self.root, self.image))


if __name__ == "__main__":
    unittest.main()
