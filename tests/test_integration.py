"""Regression coverage for history, inference and the restored report pipeline."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from app import history
from app.analytics.exports import create_zip, resolve_image_path
from app.analytics.metrics import calculate_metrics
from app.analytics.report import create_pdf
from app.pipeline import previews, process, saved_source
from app.review import review_summary, save_review
from app.uploader import from_uploads
from test_inputs import photo


class IntegrationTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_existing_database_upgrade(self):
        with history.session(self.root) as db:
            db.executescript(history.SCHEMA + "PRAGMA user_version=1;")
            db.execute("INSERT INTO surveys(id,title,created) VALUES('s','Road','2026')")
            db.execute("""INSERT INTO runs(id,survey_id,started,status,total)
                          VALUES('r','s','2026','complete',1)""")
        history.init(self.root)
        history.init(self.root)
        row = history.current(self.root, "r")
        self.assertEqual(row["weights_file"], "best.pt")
        self.assertEqual(history.output_directory(self.root, row), self.root / "outputs/r")

    def test_reviewed_export_and_reopen(self):
        class Detector:
            weights_file = "city.pt"
            model_name = "City (city.pt)"

            def predict(self, image, threshold):
                return [dict(class_id=4, confidence=.4, bbox=[1, 2, 15, 17])]

        folder = self.root / "выгрузки"
        folder.mkdir()
        source = from_uploads([("one.png", photo()), ("two.png", photo())])
        run = process(source, Detector(), .25, lambda *_: None, self.root, save_folder=folder)
        self.addCleanup(run.previews.cleanup)
        rid = run.output_directory.name
        row = history.current(self.root, rid)
        self.assertEqual(row["weights_file"], "city.pt")
        old = saved_source(self.root, row)
        self.assertEqual([entry.name for entry in old.items], ["one.png", "two.png"])
        self.assertEqual(old.items[1].read(None).size, run.sizes[1])
        for i, image_id in enumerate(run.image_ids):
            pred = image_id + "-000000"
            boxes = [dict(box_id=pred, prediction_id=pred, class_id=4, bbox=[1, 2, 15, 17],
                          decision="confirmed" if i == 0 else "rejected"),
                     dict(box_id="manual", class_id=1, bbox=[2, 3, 10, 12])]
            save_review(self.root, image_id, 0, boxes, complete=True)
        self.assertEqual(sum(r["complete"] for r in review_summary(self.root, rid).values()), 2)
        view = previews(self.root, row, reviewed=True, previous=run)
        self.assertEqual(view.model_name, Detector.model_name)
        self.assertEqual(view.revision_numbers, [1, 1])
        with patch("app.pipeline.atomic_image") as make_thumbnail:
            previews(self.root, row, previous=view)
            make_thumbnail.assert_not_called()
        metrics = calculate_metrics(view.results, .25)
        self.assertEqual(metrics["total_detections"], 3)
        self.assertEqual(metrics["average_confidence"], .4)
        self.assertEqual(metrics["scored_detections"], 1)
        self.assertEqual(sum(metrics["confidence_distribution"]["counts"]), 1)
        self.assertIsNone(metrics["image_details"][1]["Средняя уверенность"])
        self.assertEqual(len(metrics["review_images"]), 1)
        pdf = create_pdf(view.results, run_directory=view.output_directory,
                         confidence_threshold=None, model_name=view.model_name)
        path = create_zip(view.results, run_directory=view.output_directory,
                          destination=folder, include_pdf=True, pdf_bytes=pdf)
        with ZipFile(path) as archive:
            records = json.loads(archive.read("results.json"))
            self.assertEqual(records["schema_version"], 2)
            self.assertEqual(len({r["output_path"] for r in records["images"]}), 2)
            for original, item in zip(view.results, records["images"], strict=True):
                jpeg = resolve_image_path(original["output_path"], run_directory=view.output_directory)
                self.assertEqual(archive.read(item["output_path"]), jpeg.read_bytes())
        self.assertRaises(ValueError, resolve_image_path, f"{rid}/reviewed/../../outside.jpg",
                          self.root, view.output_directory)
        history.remove(self.root, rid)
        self.assertTrue((view.output_directory / "results.json").exists())
