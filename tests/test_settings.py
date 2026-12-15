import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from app.analytics.exports import create_zip, resolve_image_path
from app.analytics.panel import _save_copy
from app.analytics.report import create_pdf
from app.pipeline import process
from app.settings import read_settings, write_settings, check_folder
from model import inference
from test_inputs import bundle, photo
from test_pipeline import FakeDetector


class SettingsTests(unittest.TestCase):
    def test_roundtrip_and_validation(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "local" / "preferences.json"
            self.assertEqual(read_settings(path)["model"], "best.pt")
            values = dict(theme="dark", model="road.pt", folder=check_folder(temp))
            write_settings(values, path)
            self.assertEqual(read_settings(path), values)
            self.assertRaises(ValueError, check_folder, "relative/path")
            _save_copy(temp, "данные.csv", b"v1")
            _save_copy(temp, "данные.csv", b"v2")
            self.assertEqual((Path(temp) / "данные.csv").read_bytes(), b"v1")
            self.assertEqual((Path(temp) / "данные_1.csv").read_bytes(), b"v2")

    def test_local_weights_and_config(self):
        config = inference.configuration()
        with TemporaryDirectory() as temp, patch.object(inference, "WEIGHTS", Path(temp)):
            folder = Path(temp)
            (folder / "model_config.json").write_text(json.dumps(config), encoding="utf-8")
            (folder / "second.pt").touch()
            (folder / "best.pt").touch()
            (folder / "invalid.pt").mkdir()
            self.assertEqual(inference.weight_files(), ["best.pt", "second.pt"])
            self.assertRaises(FileNotFoundError, inference.get_detector, "../second.pt")
            self.assertRaises(ValueError, inference.Detector, "best.pt")
            self.assertIsNone(inference.model_config("second.pt")["weights_sha256"])
            (folder / "second.json").write_text('{"model_name":"YOLO test","imgsz":640}')
            self.assertEqual(inference.model_config("second.pt")["imgsz"], 640)
            with patch.object(inference, "Detector") as ctor:
                inference.get_detector("second.pt")
                inference.get_detector("second.pt")
                ctor.assert_called_once_with("second.pt")
                (folder / "second.pt").write_bytes(b"updated")
                inference.get_detector("second.pt")
                self.assertEqual(ctor.call_count, 2)
            inference._load_detector.cache_clear()

    def test_custom_run_folder_and_exports(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            destination = root / "Результаты"
            destination.mkdir()
            detector = FakeDetector()
            detector.model_name = "Другая модель (second.pt)"
            detector.weights_file = "second.pt"
            run = process(bundle({"фото.png": photo()}), detector, .32,
                          lambda *_: None, root=root, save_folder=destination)
            self.assertFalse(run.errors)
            self.assertEqual(run.model_name, detector.model_name)
            self.assertEqual(run.weights_file, "second.pt")
            self.assertEqual(run.output_directory.parent, destination)
            output = run.results[0]["output_path"]
            self.assertTrue((destination / output).is_file())
            self.assertTrue((run.output_directory / "results.json").is_file())
            self.assertRaises(ValueError, resolve_image_path, "../other/1.jpg", root, run.output_directory)
            run.previews.cleanup()
            pdf = create_pdf(run.results, model_name=run.model_name, run_directory=run.output_directory)
            archive = create_zip(run.results, destination=destination, run_directory=run.output_directory,
                                 include_pdf=True, pdf_bytes=pdf)
            with ZipFile(archive) as z:
                self.assertEqual(z.read("report.pdf"), pdf)
                self.assertEqual(z.read("images/000001.jpg"), (destination / output).read_bytes())
