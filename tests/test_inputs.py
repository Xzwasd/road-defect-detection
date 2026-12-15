from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from subprocess import CompletedProcess
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image

from app.uploader import choose_folder, from_folder, from_upload, from_uploads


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

    def test_multiple_uploads(self):
        files = [("a/1.png", photo()), ("b/1.png", photo()), ("двор.JPG", photo("JPEG"))]
        source = from_uploads(iter(files))
        self.assertEqual([item.name for item in source.items], ["1.png", "1.png", "двор.JPG"])
        self.assertTrue(all(item.read(None).size == (240, 120) for item in source.items))
        archive = ("фото.zip", bundle({"a.png": photo()}).archive)
        self.assertEqual(from_uploads([archive]).items[0].name, "a.png")
        for group in [[], [archive, archive], [archive, *files], [*files, archive]]:
            with self.assertRaises(ValueError):
                from_uploads(group)

    def test_folder(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)
            with self.assertRaises(ValueError):
                from_folder(path)
            (path / "Ямы").mkdir()
            (path / "двор.PNG").write_bytes(photo())
            (path / "Ямы" / "двор.PNG").write_bytes(photo())
            self.assertEqual(len(from_folder(path).items), 2)

    @patch("app.uploader.subprocess.run")
    def test_dialog_result_and_cancel(self, request):
        request.return_value = CompletedProcess([], 0, stdout=b"")
        self.assertIsNone(choose_folder())
        with TemporaryDirectory() as temp:
            path = Path(temp) / "Улица с пробелами"
            path.mkdir()
            (path / "1.png").write_bytes(photo())
            request.return_value = CompletedProcess([], 0, stdout=str(path).encode("utf-8"))
            self.assertEqual(choose_folder().items[0].name, "1.png")

    def test_exif_orientation(self):
        buf = BytesIO()
        metadata = Image.Exif()
        metadata[274] = 6
        Image.new("RGB", (240, 120)).save(buf, "JPEG", exif=metadata)
        data = from_upload("photo.jpeg", buf.getvalue())
        self.assertEqual(data.items[0].read(None).size, (120, 240))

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
