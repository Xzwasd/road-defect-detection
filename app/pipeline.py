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
from app.visualize import annotate
from shared.classes import CLASSES
from shared.contracts import ROOT

POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix='roadvision')
PREDICT_GATE = Lock()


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

    @property
    def url(self):
        return '/app/static/runs/' + Path(self.previews.name).name + '/'


def previews(root, row, reviewed=False):
    public = root / 'app' / 'static' / 'runs'
    public.mkdir(parents=True, exist_ok=True)
    view = Run(row['confidence'], TemporaryDirectory(dir=public, prefix=row['id'], ignore_cleanup_errors=True))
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
            from app.review import reviewed_image
            selected = reviewed_image(root, im['id'])
            if selected:
                path, boxes = selected
                number=int(Path(path).stem.rsplit("-",1)[1])
            else:
                boxes = [dict(b, box_id=p['id'], prediction_id=p['id'], source='model',decision='pending')
                         for b,p in zip(boxes,predictions,strict=True)]
        src = root/path
        dest = Path(view.previews.name)/f"{im['ordinal']:06}.jpg"
        try:
            with Image.open(src) as thumb:
                thumb.thumbnail((640,480),Image.Resampling.LANCZOS)
                thumb.save(dest.with_name('thumb-'+dest.name), quality=88)
            try:
                dest.hardlink_to(src)
            except OSError:
                shutil.copyfile(src,dest)
        except (OSError, ValueError):
            view.errors.append(f"{im['name']}: сохранённый JPEG недоступен.")
            continue
        view.sizes.append((im['width'],im['height']))
        view.results.append(dict(image_name=im['name'],output_path=path,detections=boxes,
                                 preview_file=dest.name) if reviewed else
                            dict(image_name=im['name'],output_path=path,detections=boxes))
        view.image_ids.append(im['id'])
        view.revision_numbers.append(number)
    return view


def manifest(root, run_id):
    output = root/'outputs'/run_id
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
    output = root/'outputs'/run_id
    bases = root/'.roadvision'/'bases'/run_id
    try:
        if not stop.is_set():
            history.mark(root,run_id,'running')
            detector = get_detector()
            output.mkdir(parents=True,exist_ok=True)
            bases.mkdir(parents=True,exist_ok=True)
            confidence=history.current(root,run_id)['confidence']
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
                                           dest.relative_to(root).as_posix(),boxes)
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


def launch(collection, get_detector, confidence, cfg, root=ROOT, survey_id=None):
    run_id,survey,lock=history.start(root,collection.label,len(collection.items),confidence,cfg,survey_id)
    stop=Event()
    try:
        future=POOL.submit(work,collection,get_detector,root,run_id,lock,stop,lambda *_: None)
    except BaseException:
        history.mark(root,run_id,'error','Не удалось создать фоновое задание.')
        lock.close()
        raise
    return run_id,survey,stop,future


def cancel(root, job):
    job[2].set()
    history.mark(root,job[0],'stopping')


def process(collection, detector, confidence, progress, root=ROOT):
    history.init(root)
    run_id,_,lock=history.start(root,collection.label,len(collection.items),confidence,{})
    work(collection,lambda: detector,root,run_id,lock,Event(),progress)
    return previews(root,history.current(root,run_id))
