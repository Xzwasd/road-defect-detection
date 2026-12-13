from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from PIL import Image

from app.uploader import from_folder, from_upload


def photo(fmt="PNG"):
    stream = BytesIO()
    Image.new("RGB", (240, 120), "#888888").save(stream, format=fmt)
    return stream.getvalue()


def bundle(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return from_upload("дороги.zip", stream.getvalue())


class InputTests(unittest.TestCase):
    def test_single(self):
        for ext, fmt in [("JPG", "JPEG"), ("jpeg", "JPEG"), ("pNg", "PNG")]:
            source = from_upload("Снимок." + ext, photo(fmt))
            self.assertEqual(source.items[0].read(None).size, (240, 120))
        with self.assertRaises(ValueError):
            from_upload("bad.jpg", photo()).items[0].read(None)

    def test_folder(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)
            with self.assertRaises(ValueError):
                from_folder(path)
            (path / "Ямы").mkdir()
            (path / "двор.PNG").write_bytes(photo())
            (path / "Ямы" / "двор.PNG").write_bytes(photo())
            self.assertEqual(len(from_folder(path).items), 2)

    def test_archive(self):
        with self.assertRaises(ValueError):
            from_upload("example.zip", b"bad")
        for files in [{}, {"../escape.jpg": b""}, {"C:/test.jpg": b""}]:
            with self.assertRaises(ValueError):
                bundle(files)
        source = bundle({"a/1.png": photo(), "b/1.png": photo(), "a.txt": b""})
        self.assertEqual(len(source.items), 2)
        with source.open() as archive:
            self.assertEqual(source.items[1].read(archive).mode, "RGB")
