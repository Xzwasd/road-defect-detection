"""Background execution with cooperative cancellation and durable per-image commits."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import json
import logging
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from threading import Event, Lock
from zipfile import BadZipFile
from uuid import uuid4

from PIL import Image

from app import history
from app.uploader import Collection
from app.visualize import annotate
from shared.classes import CLASSES
from shared.contracts import ROOT

POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix='roadvision')
PREDICT_GATE = Lock()
# A Streamlit websocket can go away while its worker is still running.
_JOBS = {}


def active_job(root, run_id):
    return _JOBS.get((root, run_id))


@dataclass
class SavedImage:
    name: str
    path: Path

    def read(self, archive):
        # Clean copies are lossless oriented PNGs, even for an original named *.jpg.
        with Image.open(self.path) as image:
            return image.convert("RGB")


def saved_source(root, row):
    with history.session(root) as db:
        records = db.execute("""
            SELECT name, base_path FROM images
            WHERE run_id=? AND status='ok' AND base_path IS NOT NULL ORDER BY ordinal
        """, (row["id"],))
        images = [SavedImage(im["name"], root / im["base_path"]) for im in records]
    return Collection("Сохранённые снимки", images) if images else None


@dataclass
class Run:
    confidence: float | None
    previews: TemporaryDirectory
    results: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    sizes: list = field(default_factory=list)
    image_ids: list = field(default_factory=list)
    revision: str = 'model'
    revision_numbers: list = field(default_factory=list)
    preview_files: list = field(default_factory=list)
    model_name: str = "YOLO11 nano"
    weights_file: str | None = "best.pt"
    output_directory: Path | None = None

    @property
    def url(self):
        return '/app/static/runs/' + Path(self.previews.name).name + '/'


def previews(root, row, reviewed=False, previous=None):
    from app.review import reviewed_batch
    public = root / 'app' / 'static' / 'runs'
    public.mkdir(parents=True, exist_ok=True)
    directory = history.output_directory(root, row)
    reuse = previous is not None and previous.output_directory == directory
    cache = previous.previews if reuse else TemporaryDirectory(
        dir=public, prefix=row['id'], ignore_cleanup_errors=True)
    view = Run(row['confidence'], cache, output_directory=directory,
               model_name=row["model_name"] or row["weights_file"] or "Неизвестна",
               weights_file=row["weights_file"])
    revisions = reviewed_batch(root, row) if reviewed else {}
    view.revision = 'reviewed' if reviewed else 'model'
    for im, predictions in history.images(root, row['id']):
        if im['status'] != 'ok':
            view.errors.append(f"{im['name']}: {im['error']}")
            continue
        boxes = [dict(class_id=b['class_id'], class_name=CLASSES[b['class_id']].name,
                      confidence=b['confidence'], bbox=[b[k] for k in ('x1','y1','x2','y2')])
                 for b in predictions]
        path = im['output_path']
        number=0
        if reviewed:
            selected = revisions.get(im["id"])
            if selected:
                path, boxes, number = selected
            else:
                boxes = [dict(b, box_id=p['id'], prediction_id=p['id'], source='model',decision='pending')
                         for b,p in zip(boxes,predictions,strict=True)]
        src = Path(row["save_folder"] or root) / path
        suffix = f"-rev-{number}" if number else ""
        dest = Path(view.previews.name) / f"{im['ordinal']:06}{suffix}.jpg"
        thumbnail = dest.with_name("thumb-" + dest.name)
        try:
            if not src.is_file():
                raise FileNotFoundError(src)
            if not thumbnail.exists():
                with Image.open(src) as thumb:
                    thumb.thumbnail((640, 480), Image.Resampling.LANCZOS)
                    atomic_image(thumb, thumbnail, format="JPEG", quality=88)
            if not dest.exists():
                try:
                    dest.hardlink_to(src)
                except OSError:
                    shutil.copyfile(src, dest)
        except (OSError, ValueError):
            view.errors.append(f"{im['name']}: сохранённый JPEG недоступен.")
            continue
        view.sizes.append((im['width'],im['height']))
        result = dict(image_name=im["name"], output_path=path, detections=boxes)
        if reviewed:
            result.update(image_id=im["id"], revision=number)
        view.results.append(result)
        view.preview_files.append(dest.name)
        view.image_ids.append(im['id'])
        view.revision_numbers.append(number)
    return view


def manifest(root, run_id):
    output = history.output_directory(root, history.current(root, run_id))
    output.mkdir(parents=True, exist_ok=True)
    items=[]
    for im, predictions in history.images(root,run_id):
        if im['status'] != 'ok':
            continue
        items.append(dict(image_name=im['name'], output_path=im['output_path'], detections=[
            dict(class_id=b['class_id'],class_name=CLASSES[b['class_id']].name,confidence=b['confidence'],
                 bbox=[b[k] for k in ('x1','y1','x2','y2')]) for b in predictions]))
    tmp=output/('results-'+uuid4().hex+'.tmp')
    try:
        tmp.write_text(json.dumps(items,ensure_ascii=False,indent=2),encoding='utf-8')
        tmp.replace(output/'results.json')
    finally:
        tmp.unlink(missing_ok=True)


def atomic_image(image, path, **options):
    tmp=path.with_name(path.name+'.tmp')
    try:
        image.save(tmp, **options)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def work(collection, get_detector, root, run_id, lock, stop, progress):
    row = history.current(root, run_id)
    output = history.output_directory(root, row)
    bases = root/'.roadvision'/'bases'/run_id
    try:
        if not stop.is_set():
            history.mark(root,run_id,'running')
            detector = get_detector()
            output.mkdir(parents=True,exist_ok=True)
            bases.mkdir(parents=True,exist_ok=True)
            confidence = row['confidence']
            with collection.open() as archive:
                for i,item in enumerate(collection.items, 1):
                    if stop.is_set():
                        break
                    history.set_current(root,run_id,item.name)
                    try:
                        image=item.read(archive)
                    except (ValueError,OSError,EOFError,RuntimeError,SyntaxError,BadZipFile) as error:
                        history.record(root,run_id,i,item.name,error=str(error))
                    else:
                        if stop.is_set():
                            break
                        base=bases/f'{i:06}.png'
                        dest=output/f'{i:06}.jpg'
                        try:
                            held=False
                            while not stop.is_set() and not held:
                                held=PREDICT_GATE.acquire(timeout=.1)
                            if not held:
                                break
                            try:
                                if stop.is_set():
                                    break
                                boxes=detector.predict(image,confidence)
                            finally:
                                PREDICT_GATE.release()
                            atomic_image(image,base,format='PNG')
                            atomic_image(annotate(image,boxes),dest,format='JPEG',quality=95,subsampling=0)
                        except Exception:
                            logging.exception('Не удалось обработать фото %d',i)
                            base.unlink(missing_ok=True)
                            dest.unlink(missing_ok=True)
                            history.record(root,run_id,i,item.name,error='Не удалось обработать или сохранить фото.')
                        else:
                            history.record(root,run_id,i,item.name,image.size,base.relative_to(root).as_posix(),
                                           history.relative_output(row, dest.name), boxes)
                    progress(i,len(collection.items))
        manifest(root,run_id)
        row=history.current(root,run_id)
        done=row['saved']+row['skipped']==row['total']
        history.mark(root,run_id,'complete' if done else 'cancelled')
    except Exception as error:
        logging.exception('Ошибка запуска %s',run_id)
        try:
            manifest(root,run_id)
        finally:
            history.mark(root,run_id,'error',str(error))
    finally:
        lock.close()


def launch(collection, get_detector, confidence, cfg, root=ROOT, survey_id=None, save_folder=None):
    run_id, survey, lock = history.start(root, collection.label, len(collection.items),
                                         confidence, cfg, survey_id, save_folder)
    stop=Event()
    try:
        future=POOL.submit(work,collection,get_detector,root,run_id,lock,stop,lambda *_: None)
    except BaseException:
        history.mark(root,run_id,'error','Не удалось создать фоновое задание.')
        lock.close()
        raise
    job = run_id, survey, stop, future
    key = (root, run_id)
    _JOBS[key] = job
    future.add_done_callback(lambda _: _JOBS.pop(key, None))
    return job


def cancel(root, job):
    job[2].set()
    history.mark(root,job[0],'stopping')


def process(collection, detector, confidence, progress, root=ROOT, *, save_folder=None):
    history.init(root)
    cfg = dict(model_name=getattr(detector, "model_name", "YOLO11 nano"),
               weights_file=getattr(detector, "weights_file", "best.pt"))
    run_id, _, lock = history.start(root, collection.label, len(collection.items), confidence,
                                    cfg, save_folder=save_folder)
    work(collection,lambda: detector,root,run_id,lock,Event(),progress)
    return previews(root,history.current(root,run_id))
