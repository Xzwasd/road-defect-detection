"""Local and in-memory inputs. ZIP member names are never used as disk paths."""
from collections.abc import Iterable
from contextlib import nullcontext
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PureWindowsPath
import subprocess
import sys
from zipfile import BadZipFile, ZipFile, ZipInfo

from PIL import Image, ImageOps

FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}
MAX_FILE = 64 * 1024**2
MAX_PIXELS = 48_000_000
MAX_ARCHIVE = 4 * 1024**3


@dataclass
class Entry:
    name: str
    source: Path | ZipInfo | bytes

    def read(self, archive: ZipFile | None) -> Image.Image:
        if isinstance(self.source, Path):
            handle = self.source.open("rb")
        elif isinstance(self.source, ZipInfo):
            handle = archive.open(self.source)
        else:
            handle = BytesIO(self.source)
        with handle:
            raw = handle.read(MAX_FILE + 1)
        if len(raw) > MAX_FILE:
            raise ValueError("Размер фото превышает 64 МБ.")
        try:
            with Image.open(BytesIO(raw), formats=("JPEG", "PNG")) as image:
                if image.format != FORMATS.get(Path(self.name).suffix.lower()):
                    raise ValueError("Расширение файла не совпадает с форматом фото.")
                if image.width * image.height > MAX_PIXELS:
                    raise ValueError("Разрешение превышает 48 мегапикселей.")
                return ImageOps.exif_transpose(image).convert("RGB")
        # Ultralytics may try an optional HEIF decoder on unidentified input.
        except (OSError, ImportError, Image.DecompressionBombError) as error:
            raise ValueError("Файл повреждён или имеет неверный формат.") from error


@dataclass
class Collection:
    label: str
    items: list[Entry]
    archive: bytes | None = None

    def __post_init__(self):
        if not self.items:
            raise ValueError("Нет фотографий в формате JPG, JPEG или PNG.")

    def open(self):
        return ZipFile(BytesIO(self.archive)) if self.archive is not None else nullcontext()


def from_upload(name: str, data: bytes) -> Collection:
    file = PureWindowsPath(name)
    if file.suffix.lower() == ".zip":
        return from_zip(file.name, data)
    if file.suffix.lower() not in FORMATS:
        raise ValueError("Выберите JPG, JPEG, PNG или ZIP.")
    return Collection(file.name, [Entry(file.name, data)])


def from_uploads(files: Iterable[tuple[str, bytes]]) -> Collection:
    """Combine the browser selection without deduplicating equal base names."""
    items = []
    total = 0
    archive = None
    for name, data in files:
        if archive or PureWindowsPath(name).suffix.lower() == ".zip" and items:
            raise ValueError("Загрузите один ZIP отдельно от других файлов.")
        source = from_upload(name, data)
        if source.archive is not None:
            archive = source
            continue
        total += len(data)
        if len(items) >= 10_000 or total > MAX_ARCHIVE:
            raise ValueError("За один раз можно загрузить до 10 000 фото и 4 ГБ. Разделите снимки на несколько групп.")
        items.extend(source.items)
    if archive:
        return archive
    return Collection(items[0].name if len(items) == 1 else "Выбранные снимки", items)


def from_folder(folder: Path) -> Collection:
    if not folder.is_dir():
        raise ValueError("Не удалось открыть выбранную папку.")
    items = [Entry(path.name, path) for path in sorted(folder.rglob("*"))
             if path.suffix.lower() in FORMATS and path.is_file() and not path.is_symlink()]
    return Collection(folder.name or str(folder), items)


def choose_folder() -> Collection | None:
    path = pick_directory()
    return from_folder(path) if path else None


def pick_directory() -> Path | None:
    # Tk must run on its own main thread, independently of Streamlit's worker.
    dialog = Path(__file__).with_name("folder_dialog.py")
    process = subprocess.run([sys.executable, str(dialog)], capture_output=True)
    if process.returncode:
        raise RuntimeError("Не удалось открыть диалог Windows. Проверьте установку Tk.")
    path = process.stdout.decode("utf-8").strip()
    return Path(path) if path else None


def from_zip(name: str, data: bytes) -> Collection:
    try:
        with ZipFile(BytesIO(data)) as archive:
            items = []
            total = 0
            for info in archive.infolist():
                path = PureWindowsPath(info.filename)
                if info.is_dir() or path.suffix.lower() not in FORMATS:
                    continue
                if path.anchor or ".." in path.parts:
                    raise ValueError("В ZIP есть небезопасные пути. Проверьте содержимое.")
                total += info.file_size
                if total > MAX_ARCHIVE or len(items) >= 10_000:
                    raise ValueError("Допустимо до 10 000 фото и 4 ГБ данных внутри ZIP.")
                items.append(Entry(path.name, info))
            return Collection(name, items, data)
    except BadZipFile as error:
        raise ValueError("Не удалось прочитать ZIP. Проверьте целостность архива.") from error
