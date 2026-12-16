"""Private persisted runs and original detector results."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sqlite3
from uuid import uuid4

ACTIVE = ('queued', 'running', 'stopping')
STATUSES = dict(queued='В очереди', running='Выполняется', stopping='Останавливается',
                complete='Завершено', cancelled='Отменено', error='Ошибка', interrupted='Прервано')
SCHEMA = """
CREATE TABLE IF NOT EXISTS surveys(id TEXT PRIMARY KEY, title TEXT NOT NULL, address TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '', created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, survey_id TEXT NOT NULL REFERENCES surveys ON DELETE CASCADE,
  started TEXT NOT NULL, finished TEXT, status TEXT NOT NULL, confidence REAL, nms_iou REAL, imgsz INTEGER,
  weights_sha256 TEXT, version TEXT, total INTEGER NOT NULL, saved INTEGER NOT NULL DEFAULT 0,
  skipped INTEGER NOT NULL DEFAULT 0, current TEXT, error TEXT, imported_from TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS images(id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs ON DELETE CASCADE,
  ordinal INTEGER NOT NULL, name TEXT NOT NULL, width INTEGER, height INTEGER, base_path TEXT, output_path TEXT,
  status TEXT NOT NULL, error TEXT, UNIQUE(run_id, ordinal));
CREATE TABLE IF NOT EXISTS predictions(id TEXT PRIMARY KEY, image_id TEXT NOT NULL REFERENCES images ON DELETE CASCADE,
  class_id INTEGER NOT NULL, confidence REAL NOT NULL, x1 REAL, y1 REAL, x2 REAL, y2 REAL);
CREATE TABLE IF NOT EXISTS revisions(id INTEGER PRIMARY KEY, image_id TEXT NOT NULL REFERENCES images ON DELETE CASCADE,
  number INTEGER NOT NULL, previous_id INTEGER REFERENCES revisions, complete INTEGER NOT NULL, created TEXT NOT NULL,
  UNIQUE(image_id, number));
CREATE TABLE IF NOT EXISTS review_boxes(revision_id INTEGER NOT NULL REFERENCES revisions ON DELETE CASCADE,
  box_id TEXT NOT NULL, prediction_id TEXT REFERENCES predictions, source TEXT NOT NULL, decision TEXT NOT NULL,
  class_id INTEGER NOT NULL, confidence REAL, x1 REAL, y1 REAL, x2 REAL, y2 REAL, PRIMARY KEY(revision_id, box_id));
CREATE INDEX IF NOT EXISTS predictions_image ON predictions(image_id);
CREATE INDEX IF NOT EXISTS runs_survey ON runs(survey_id);
"""


def now():
    return datetime.now(timezone.utc).isoformat()


def connect(root):
    storage = Path(root) / '.roadvision'
    storage.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(storage / 'roadvision.sqlite3', timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    return db


@contextmanager
def session(root):
    db = connect(root)
    try:
        with db:
            yield db
    finally:
        db.close()


def init(root):
    with session(root) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] == 0:
            db.execute("PRAGMA journal_mode=WAL")
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > 2:
            raise RuntimeError("База создана более новой версией приложения.")
        if version == 0:
            for statement in SCHEMA.split(";"):
                if statement.strip():
                    db.execute(statement)
        if version < 2:
            db.execute("ALTER TABLE runs ADD COLUMN save_folder TEXT")
            db.execute("ALTER TABLE runs ADD COLUMN weights_file TEXT")
            db.execute("ALTER TABLE runs ADD COLUMN model_name TEXT")
            db.execute("UPDATE runs SET weights_file='best.pt' WHERE imported_from IS NULL")
            db.execute("PRAGMA user_version=2")


def output_directory(root, row):
    return (Path(row["save_folder"]) if row["save_folder"] else root / "outputs") / row["id"]


def relative_output(row, filename):
    prefix = Path() if row["save_folder"] else Path("outputs")
    return (prefix / row["id"] / filename).as_posix()


class RunLock:
    """An OS lock released by the kernel on exit; PID reuse does not matter."""
    def __init__(self, root, run_id):
        folder = Path(root) / '.roadvision' / 'locks'
        folder.mkdir(parents=True, exist_ok=True)
        self.handle = (folder / (run_id + '.lock')).open('a+b')
        try:
            if self.handle.tell() == 0:
                self.handle.write(b'0')
                self.handle.flush()
            self.handle.seek(0)
            if __import__('os').name == 'nt':
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            self.handle.close()
            raise

    def close(self):
        self.handle.close()


def start(root, label, total, confidence, cfg, survey_id=None, save_folder=None):
    run_id = uuid4().hex
    lock = RunLock(root, run_id)
    try:
        with session(root) as db:
            if survey_id is None:
                survey_id = uuid4().hex
                db.execute('INSERT INTO surveys(id,title,created) VALUES(?,?,?)', (survey_id, label, now()))
            db.execute("""INSERT INTO runs(id,survey_id,started,status,confidence,nms_iou,imgsz,weights_sha256,version,total,
                                          save_folder,weights_file,model_name)
                          VALUES(?,?,?,'queued',?,?,?,?,?,?,?,?,?)""",
                       (run_id, survey_id, now(), confidence, cfg.get('nms_iou'), cfg.get('imgsz'),
                        cfg.get('weights_sha256'), cfg.get('ultralytics_version'), total,
                        str(Path(save_folder).resolve()) if save_folder else None,
                        cfg.get("weights_file", "best.pt"), cfg.get("model_name")))
    except BaseException:
        lock.close()
        raise
    return run_id, survey_id, lock


def current(root, run_id):
    with session(root) as db:
        return db.execute('SELECT * FROM runs WHERE id=?', (run_id,)).fetchone()


def mark(root, run_id, status, error=None):
    with session(root) as db:
        if status in ACTIVE:
            prev = {'running': ('queued',), 'stopping': ('queued', 'running')}[status]
            db.execute("UPDATE runs SET status=? WHERE id=? AND status IN (" + ','.join('?'*len(prev)) + ')',
                       (status, run_id, *prev))
        else:
            db.execute('UPDATE runs SET status=?, finished=?, current=NULL,error=? WHERE id=?',
                       (status, now(), error, run_id))


def set_current(root, run_id, name):
    with session(root) as db:
        db.execute('UPDATE runs SET current=? WHERE id=?', (name,run_id))


def record(root, run_id, i, name, size=None, base=None, output=None, boxes=(), error=None):
    image_id = f'{run_id}-{i:06}'
    with session(root) as db:
        insert_image(db, run_id, i, name, size, base, output, boxes, error)
        db.execute('UPDATE runs SET saved=saved+?, skipped=skipped+? WHERE id=?',
                   (int(error is None), int(error is not None), run_id))
    return image_id


def insert_image(db, run_id, i, name, size, base, output, boxes, error):
    image_id = f'{run_id}-{i:06}'
    db.execute('INSERT INTO images VALUES(?,?,?,?,?,?,?,?,?,?)',
               (image_id, run_id, i, name, *(size or (None,None)), base, output, 'ok' if error is None else 'error',error))
    db.executemany('INSERT INTO predictions VALUES(?,?,?,?,?,?,?,?)',
                   [(f'{image_id}-{n:06}', image_id, b['class_id'], b['confidence'], *b['bbox'])
                    for n,b in enumerate(boxes)])


def images(root, run_id):
    with session(root) as db:
        entries = db.execute('SELECT * FROM images WHERE run_id=? ORDER BY ordinal',(run_id,)).fetchall()
        preds = db.execute('''SELECT p.* FROM predictions p JOIN images i ON i.id=p.image_id
                              WHERE i.run_id=? ORDER BY i.ordinal,p.id''',(run_id,)).fetchall()
    grouped = {im['id']: [] for im in entries}
    for box in preds:
        grouped[box['image_id']].append(box)
    return [(im, grouped[im['id']]) for im in entries]


def list_runs(root):
    """Lightweight index for startup, filtering and recovery, without scanning images."""
    with session(root) as db:
        return db.execute("""
            SELECT r.*, s.title, s.address, s.note
            FROM runs r JOIN surveys s ON s.id=r.survey_id ORDER BY r.started DESC, r.id
        """).fetchall()


def surveys(root, run_ids=None):
    """Fetch counts for the visible page using only the latest review of each image."""
    if run_ids is not None and not run_ids:
        return []
    where = "" if run_ids is None else "WHERE r.id IN (" + ",".join("?" * len(run_ids)) + ")"
    with session(root) as db:
        return db.execute(f"""
            SELECT r.*, s.title, s.address, s.note,
                   count(v.id) AS reviewed, coalesce(sum(v.complete), 0) AS checked,
                   sum(EXISTS(SELECT 1 FROM predictions p WHERE p.image_id=i.id)) AS detected
            FROM runs r JOIN surveys s ON s.id=r.survey_id
            LEFT JOIN images i ON i.run_id=r.id AND i.status='ok'
            LEFT JOIN revisions v ON v.id=(
                SELECT id FROM revisions WHERE image_id=i.id ORDER BY number DESC LIMIT 1
            )
            {where}
            GROUP BY r.id ORDER BY r.started DESC, r.id
        """, run_ids or ()).fetchall()


def metadata(root, survey_id, title, address, note):
    with session(root) as db:
        db.execute('UPDATE surveys SET title=?,address=?,note=? WHERE id=?',
                   (title.strip() or 'Без названия',address.strip(),note.strip(),survey_id))


def remove(root, run_id):
    with session(root) as db:
        row = db.execute('SELECT * FROM runs WHERE id=?',(run_id,)).fetchone()
        if row is None or row['status'] in ACTIVE:
            raise ValueError('Нельзя удалить выполняющийся или отсутствующий запуск.')
        db.execute('DELETE FROM runs WHERE id=?',(run_id,))
        db.execute('DELETE FROM surveys WHERE id=? AND NOT EXISTS (SELECT 1 FROM runs WHERE survey_id=?)',
                   (row['survey_id'],row['survey_id']))
    # Never recursively delete a user-selected output directory.
    folders = [Path(root)/'.roadvision'/'bases'/run_id]
    if not row["save_folder"]:
        folders.append(Path(root)/'outputs'/run_id)
    for folder in folders:
        if folder.is_dir():
            shutil.rmtree(folder)


def recover(root):
    for row in list_runs(root):
        if row['status'] not in ACTIVE:
            continue
        try:
            lock = RunLock(root,row['id'])
        except OSError:
            continue
        try:
            live = current(root,row['id'])
            if live and live['status'] in ACTIVE:
                mark(root,row['id'],'interrupted')
        finally:
            lock.close()


def import_legacy(root, manifest):
    from PIL import Image
    root, manifest = Path(root).resolve(), Path(manifest).resolve()
    relative = manifest.relative_to(root/'outputs')
    if len(relative.parts) != 2 or manifest.name != 'results.json':
        raise ValueError('Недопустимый путь к старому результату.')
    data = json.loads(manifest.read_text(encoding='utf-8'))
    run_id = uuid4().hex
    output = root/'outputs'/run_id
    plan=[]
    for i, item in enumerate(data, 1):
        p = (root/item['output_path']).resolve()
        if p.parent != manifest.parent or p.suffix.lower() not in ('.jpg','.jpeg'):
            raise ValueError('Неверный путь к JPEG в старом результате.')
        with Image.open(p) as im:
            im.verify()
            size = im.size
        target=output / f'{i:06}.jpg'
        plan.append((item,p,target,size))
    with session(root) as db:
        db.execute('BEGIN IMMEDIATE')
        seen=db.execute('SELECT id FROM runs WHERE id=? OR imported_from=?',(manifest.parent.name,relative.as_posix())).fetchone()
        if seen:
            return seen['id']
        try:
            output.mkdir(parents=True)
            stamp=now()
            db.execute('INSERT INTO surveys(id,title,created) VALUES(?,?,?)',(run_id,'Импорт: '+manifest.parent.name,stamp))
            db.execute("""INSERT INTO runs(id,survey_id,started,finished,status,total,saved,imported_from)
                          VALUES(?,?,?,?,'complete',?,?,?)""",(run_id,run_id,stamp,stamp,len(plan),len(plan),relative.as_posix()))
            for i,(item,p,target,size) in enumerate(plan,1):
                shutil.copyfile(p,target)
                insert_image(db,run_id,i,item['image_name'],size,None,target.relative_to(root).as_posix(),item['detections'],None)
        except BaseException:
            shutil.rmtree(output,ignore_errors=True)
            raise
    return run_id
