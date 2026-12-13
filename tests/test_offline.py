import sys
import unittest


class OfflineIntegration(unittest.TestCase):
    def test_inference_without_network(self):
        # Isolate the socket guard and the detector cache in a fresh interpreter.
        import subprocess
        result = subprocess.run([sys.executable, "-c", OFFLINE_CHECK], capture_output=True,
                                text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


OFFLINE_CHECK = """
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
attempts = []

def deny_network(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        attempts.append(event)
        raise OSError("Offline test")

sys.addaudithook(deny_network)
from PIL import Image
from app.pipeline import process
from app.uploader import from_folder
from model.inference import get_detector

with TemporaryDirectory() as temp:
    root = Path(temp)
    photos = root / 'photos'
    photos.mkdir()
    Image.new("RGB", (850, 500), "gray").save(photos / "a.jpg")
    source = from_folder(photos)
    detector = get_detector()
    for conf in (0.25, 0.75):
        run = process(source, detector, conf, lambda i, n: None, root=root)
        assert not run.errors and len(run.results) == 1, run.errors
        assert (root / run.results[0]["output_path"]).is_file()
        run.previews.cleanup()
assert not attempts, attempts
"""
