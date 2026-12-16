from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from PIL import Image
from app import history
from app.pipeline import active_job,cancel,launch,previews,work
from app.uploader import Collection,Entry
from test_inputs import photo

def source(n=3):
    return Collection('Улица', [Entry('дорога.png',photo()) for _ in range(n)])

class Detector:
    def __init__(self):
        self.started,self.unlock=Event(),Event()
        self.calls=0
    def predict(self,*_):
        self.calls+=1
        self.started.set()
        if not self.unlock.wait(4):
            raise RuntimeError('test timeout')
        return [dict(class_id=4,confidence=.8,bbox=[1,2,20,30])]

class HistoryTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        history.init(self.root)

    def test_cancel_during_inference_and_reload(self):
        det=Detector()
        job=launch(source(),lambda:det,.25,{},self.root)
        self.assertTrue(det.started.wait(4))
        self.assertIs(active_job(self.root, job[0]), job)
        history.recover(self.root)
        self.assertEqual(history.current(self.root,job[0])['status'],'running')
        cancel(self.root,job)
        cancel(self.root,job)
        self.assertEqual(history.current(self.root,job[0])['status'],'stopping')
        det.unlock.set()
        job[3].result(4)
        row=history.current(self.root,job[0])
        self.assertEqual((row['status'],row['saved'],row['skipped'],det.calls),('cancelled',1,0,1))
        view=previews(self.root,row)
        self.addCleanup(view.previews.cleanup)
        self.assertEqual(len(view.results),1)
        self.assertEqual(view.results[0]['detections'][0]['confidence'],.8)
        self.assertEqual(det.calls,1)
        self.assertTrue((self.root/'outputs'/job[0]/'results.json').is_file())
        retry=launch(source(2),lambda:det,.45,{},self.root,job[1])
        retry[3].result(4)
        self.assertNotEqual(job[0],retry[0])
        images=history.images(self.root,retry[0])
        self.assertEqual(images[0][0]['name'],images[1][0]['name'])
        self.assertNotEqual(images[0][0]['id'],images[1][0]['id'])

    def test_history_counts_original_photos_and_only_latest_review(self):
        from app.review import save_review
        rid, survey, lock = history.start(self.root, "Test", 2, .25, {})
        self.addCleanup(lock.close)
        Image.new("RGB", (50, 50)).save(self.root / "base.png")
        box = dict(class_id=4, confidence=.9, bbox=[1, 2, 20, 30])
        image = history.record(self.root, rid, 1, "same.png", (50, 50),
                               "base.png", "one.jpg", [box, box])
        history.record(self.root, rid, 2, "same.png", (50, 50), "base.png", "two.jpg")
        history.mark(self.root, rid, "complete")
        other, _, other_lock = history.start(self.root, "Test", 2, .75, {}, survey)
        self.addCleanup(other_lock.close)
        decisions = [dict(box, decision="confirmed", box_id=f"{image}-{i:06}",
                          prediction_id=f"{image}-{i:06}") for i in range(2)]
        save_review(self.root, image, 0, decisions, complete=True)
        record, = history.surveys(self.root, [rid])
        self.assertEqual((record["detected"], record["checked"], record["reviewed"]), (1, 1, 1))
        save_review(self.root, image, 1, [], restore=True)
        rows = {r["id"]: r for r in history.surveys(self.root)}
        self.assertEqual((rows[rid]["checked"], rows[rid]["reviewed"]), (0, 1))
        self.assertEqual((rows[other]["detected"], rows[other]["checked"]), (0, 0))
        self.assertEqual(history.surveys(self.root, []), [])

    def test_cancel_before_first_and_on_final(self):
        det=Detector()
        stop=Event()
        stop.set()
        rid,_,lock=history.start(self.root,'до старта',1,.25,{})
        work(source(1),lambda: self.fail('loaded model'),self.root,rid,lock,stop,lambda *_:None)
        self.assertEqual(history.current(self.root,rid)['status'],'cancelled')
        job=launch(source(1),lambda:det,.25,{},self.root)
        self.assertTrue(det.started.wait(4))
        cancel(self.root,job)
        det.unlock.set()
        job[3].result(4)
        self.assertEqual(history.current(self.root,job[0])['status'],'complete')

    def test_recover_after_owner_gone(self):
        rid,_,lock=history.start(self.root,'исследование',1,.25,{})
        history.mark(self.root,rid,'running')
        history.recover(self.root)
        self.assertEqual(history.current(self.root,rid)['status'],'running')
        lock.close()
        history.recover(self.root)
        self.assertEqual(history.current(self.root,rid)['status'],'interrupted')

    def test_legacy_readonly_no_duplicate_and_remove_copies_only(self):
        folder=self.root/'outputs'/'old'
        folder.mkdir(parents=True)
        Image.new('RGB',(32,32)).save(folder/'pic.jpg')
        path=folder/'results.json'
        path.write_text('[{"image_name":"a.jpg","output_path":"outputs/old/pic.jpg","detections":[]}]')
        rid=history.import_legacy(self.root,path)
        self.assertEqual(history.import_legacy(self.root,path),rid)
        self.assertIsNone(history.current(self.root,rid)['confidence'])
        self.assertIsNone(history.images(self.root,rid)[0][0]['base_path'])
        history.remove(self.root,rid)
        self.assertTrue(path.is_file())
