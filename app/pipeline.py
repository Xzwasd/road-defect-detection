"""One private preview directory per active run, persistent results under outputs."""
from dataclasses import dataclass, field
import json
import logging
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import BadZipFile

from PIL import Image

from app.uploader import Collection
from app.visualize import annotate
from shared.contracts import ImageResult, ROOT


@dataclass
class Run:
    confidence: float
    previews: TemporaryDirectory
    results: list[ImageResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    sizes: list[tuple[int, int]] = field(default_factory=list)

    model_name: str = "YOLO11 nano"
    weights_file: str = "best.pt"
    output_directory: Path | None = None

    @property
    def url(self):
        return "/app/static/runs/" + Path(self.previews.name).name + "/"


def process(collection: Collection, detector, confidence: float, progress, root=ROOT, *, save_folder=None) -> Run:
    token = uuid4().hex
    output = (Path(save_folder) if save_folder else root / "outputs") / token
    output.mkdir(parents=True)
    public = root / "app" / "static" / "runs"
    public.mkdir(parents=True, exist_ok=True)
    run = Run(confidence, TemporaryDirectory(dir=public, prefix=token, ignore_cleanup_errors=True))
    run.model_name = getattr(detector, "model_name", run.model_name)
    run.weights_file = getattr(detector, "weights_file", run.weights_file)
    run.output_directory = output
    previews = Path(run.previews.name)
    with collection.open() as archive:
        for i, item in enumerate(collection.items, 1):
            try:
                try:
                    image = item.read(archive)
                except (ValueError, OSError, EOFError, BadZipFile, RuntimeError, SyntaxError) as error:
                    run.errors.append(f"{item.name} — {error}")
                    continue
                boxes = detector.predict(image, confidence)
                render = annotate(image, boxes)
                name = f"{i:06}.jpg"
                path = output / name
                render.save(path, quality=95, subsampling=0)
                # Hard links expose only processed JPEGs and require no extra disk space on NTFS.
                try:
                    (previews / name).hardlink_to(path)
                except OSError:
                    shutil.copyfile(path, previews / name)
                run.sizes.append(render.size)
                render.thumbnail((640, 480), Image.Resampling.LANCZOS)
                render.save(previews / ("thumb-" + name), quality=88)
                run.results.append(ImageResult(image_name=item.name,
                                               output_path=path.relative_to(save_folder or root).as_posix(),
                                               detections=boxes))
            except Exception:
                logging.exception("Ошибка обработки фото %d", i)
                run.errors.append(f"{item.name} — не удалось обработать или сохранить фото. "
                                  "Проверьте файл, свободную память и место на диске.")
                if len(run.sizes) > len(run.results):
                    run.sizes.pop()
            finally:
                progress(i, len(collection.items))
    (output / "results.json").write_text(json.dumps(run.results, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    return run
