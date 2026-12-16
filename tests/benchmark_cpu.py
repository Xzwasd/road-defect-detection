"""Non-evaluative timing of a fixed synthetic collection; run from repo root."""
import json
import math
from pathlib import Path
import platform
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from PIL import Image, ImageDraw
import torch

from app.pipeline import process
from app.uploader import from_folder
from model.inference import configuration, get_detector

def p95(values):
    return sorted(values)[math.ceil(len(values)*.95)-1]

def stats(values):
    return dict(median_ms=round(1000*median(values),2),p95_ms=round(1000*p95(values),2))

def main():
    conf=.25
    cfg=configuration()
    torch.set_num_threads(2)
    with TemporaryDirectory() as work:
        root=Path(work)
        source=root/'synthetic'
        source.mkdir()
        for i in range(12):
            im=Image.new('RGB',(960,640),(110+i,115+i,119+i))
            d=ImageDraw.Draw(im)
            d.line([(30,20+i*9),(320,320),(860,530-i*4)],fill=(40,40,40),width=4+i%4)
            im.save(source/f'{i:02}.jpg')
        collection=from_folder(source)
        first=collection.items[0].read(None)
        cold=perf_counter()
        det=get_detector()
        det.params['device']='cpu'
        det.predict(first,conf)
        cold=perf_counter()-cold
        timings=[]
        full=[]
        tick=perf_counter()
        class Timed:
            def predict(self,image,confidence):
                t=perf_counter()
                boxes=det.predict(image,confidence)
                timings.append(perf_counter()-t)
                return boxes
        def progress(*_):
            nonlocal tick
            now=perf_counter()
            full.append(now-tick)
            tick=now
        start=perf_counter()
        run=process(collection,Timed(),conf,progress,root/'run')
        elapsed=perf_counter()-start
        cpu=platform.processor()
        if Path('/proc/cpuinfo').is_file():
            cpu=next((x.split(':',1)[1].strip() for x in Path('/proc/cpuinfo').read_text().splitlines() if x.startswith('model name')),cpu)
        print(json.dumps(dict(os=platform.platform(),cpu=cpu,threads=torch.get_num_threads(),
            torch=torch.__version__,ultralytics=__import__('ultralytics').__version__,
            samples=len(collection.items),successful=len(run.results),source='synthetic JPEG 960x640',
            imgsz=cfg['imgsz'],confidence=conf,nms_iou=cfg['nms_iou'],
            weights_sha256=cfg['weights_sha256'],cold_load_and_first_forward_ms=round(cold*1000,2),
            predict_including_io_of_tensors_and_nms=stats(timings),file_cycle=stats(full),
            batch_duration_s=round(elapsed,3),files_per_second=round(len(run.results)/elapsed,3)),indent=2))
if __name__=='__main__':
    main()
