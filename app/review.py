"""Non-destructive, versioned review of one processed photograph."""
import base64
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from PIL import Image

from app.history import connect, output_directory, relative_output
from app.visualize import annotate
from shared.classes import CLASSES

ACTIVE = {"pending", "confirmed", "edited", "added"}


class ReviewConflict(ValueError):
    pass


def _latest(db, image_id):
    return db.execute("SELECT * FROM revisions WHERE image_id=? ORDER BY number DESC LIMIT 1",
                      (image_id,)).fetchone()


def _box(row, original=False):
    class_id = row["class_id"]
    return dict(box_id=row["id"] if original else row["box_id"],
                prediction_id=row["id"] if original else row["prediction_id"],
                source="model" if original else row["source"],
                decision="pending" if original else row["decision"],
                class_id=class_id, class_name=CLASSES[class_id].name,
                confidence=row["confidence"], bbox=[row[k] for k in ("x1", "y1", "x2", "y2")])


def _path(image_id, number):
    return Path("reviewed") / image_id / f"rev-{number}.jpg"


def review_summary(root, run_id):
    """One indexed lookup per image in one database request, including unreviewed photos."""
    with closing(connect(root)) as db:
        rows = db.execute("""
            SELECT i.id, i.ordinal, i.name, v.number, v.complete
            FROM images i LEFT JOIN revisions v ON v.id=(
                SELECT id FROM revisions WHERE image_id=i.id ORDER BY number DESC LIMIT 1
            )
            WHERE i.run_id=? AND i.status='ok' ORDER BY i.ordinal
        """, (run_id,))
        return {r["id"]: r for r in rows}


def reviewed_batch(root, run):
    """Read the latest boxes and their image revisions from one consistent snapshot."""
    results = {}
    with closing(connect(root)) as db:
        rows = db.execute("""
            SELECT i.id AS photo, v.number, b.* FROM images i
            JOIN revisions v ON v.id=(
                SELECT id FROM revisions WHERE image_id=i.id ORDER BY number DESC LIMIT 1
            )
            LEFT JOIN review_boxes b ON b.revision_id=v.id
            WHERE i.run_id=? ORDER BY i.ordinal, b.box_id
        """, (run["id"],))
        for row in rows:
            image_id, number = row["photo"], row["number"]
            if image_id not in results:
                results[image_id] = (relative_output(run, _path(image_id, number)), [], number)
            if row["decision"] in ACTIVE:
                results[image_id][1].append(_box(row))
    return results


def reviewed_image(root, image_id):
    with closing(connect(root)) as db:
        rev = _latest(db, image_id)
        if rev is None:
            return None
        run = db.execute("SELECT r.* FROM runs r JOIN images i ON i.run_id=r.id WHERE i.id=?",
                         (image_id,)).fetchone()
        boxes = [_box(b) for b in db.execute("SELECT * FROM review_boxes WHERE revision_id=? ORDER BY box_id",
                                            (rev["id"],)) if b["decision"] in ACTIVE]
        return relative_output(run, _path(image_id, rev["number"])), boxes


def review_number(root, image_id):
    with closing(connect(root)) as db:
        rev = _latest(db, image_id)
        return rev["number"] if rev else 0


def revision_status(root, image_id):
    with closing(connect(root)) as db:
        rev = _latest(db, image_id)
        return "Проверено" if rev and rev["complete"] else ("Проверяется" if rev else "Не проверено")


def _normalize(boxes, originals, width, height, complete):
    import math
    normalized, seen = [], set()
    for box in boxes:
        key = box["box_id"]
        if not isinstance(key, str) or not key or len(key) > 128 or key in seen:
            raise ValueError("Повторяющийся или неверный идентификатор рамки.")
        seen.add(key)
        prediction = box.get("prediction_id")
        orig = originals.get(prediction)
        if prediction is not None and (orig is None or key != prediction):
            raise ValueError("Неизвестное исходное предсказание.")
        class_id = int(box["class_id"])
        if class_id not in CLASSES:
            raise ValueError("Неизвестный класс.")
        x1, y1, x2, y2 = map(float, box["bbox"])
        if not all(map(math.isfinite, (x1, y1, x2, y2))):
            raise ValueError("Некорректные координаты.")
        x1, x2 = sorted(max(0, min(width - 1, x)) for x in (x1, x2))
        y1, y2 = sorted(max(0, min(height - 1, y)) for y in (y1, y2))
        bbox = [x1, y1, x2, y2]
        if orig and list(box["bbox"]) == orig["bbox"]:
            bbox = orig["bbox"]
        if bbox[0] >= bbox[2] or bbox[1] >= bbox[3]:
            raise ValueError("Рамка должна иметь ненулевую площадь внутри снимка.")
        decision = box.get("decision")
        if orig is None:
            source, decision, confidence = "manual", "added", None
        elif decision == "rejected":
            source, confidence = "model", None
        elif bbox != orig["bbox"] or class_id != orig["class_id"]:
            source, decision, confidence = "human", "edited", None
        elif decision in ("pending", "confirmed", "edited"):
            source, confidence = "model", orig["confidence"]
            decision = "confirmed" if decision == "edited" else decision
        else:
            raise ValueError("Неизвестное решение по рамке.")
        normalized.append(dict(box_id=key, prediction_id=prediction, source=source,
                               decision=decision, class_id=class_id, class_name=CLASSES[class_id].name,
                               confidence=confidence, bbox=bbox))
    if not originals.keys() <= seen:
        raise ValueError("Исходные предложения должны остаться в журнале.")
    if complete and any(b["decision"] == "pending" for b in normalized):
        raise ValueError("Сначала примите решение по всем предложениям.")
    return normalized


def save_review(root, image_id, expected, boxes, complete=False, restore=False):
    with closing(connect(root)) as db:
        image = db.execute("SELECT * FROM images WHERE id=?", (image_id,)).fetchone()
        if not image or not image["base_path"] or not (root / image["base_path"]).is_file():
            raise ValueError("Чистая основа недоступна: редактирование невозможно.")
        originals = {b["id"]: _box(b, True) for b in db.execute(
            "SELECT * FROM predictions WHERE image_id=?", (image_id,))}
        if restore:
            boxes, complete = list(originals.values()), False
        normalized = _normalize(boxes, originals, image["width"], image["height"], complete)
        run = db.execute("SELECT * FROM runs WHERE id=?", (image["run_id"],)).fetchone()
        final = output_directory(root, run) / _path(image_id, expected + 1)
        final.parent.mkdir(parents=True, exist_ok=True)
        temp = final.with_name(uuid4().hex + ".tmp")
        installed = False
        try:
            with Image.open(root / image["base_path"]) as base:
                annotate(base.convert("RGB"), [b for b in normalized if b["decision"] in ACTIVE]).save(
                    temp, format="JPEG", quality=95, subsampling=0)
            with db:
                db.execute("BEGIN IMMEDIATE")
                latest = _latest(db, image_id)
                if (latest["number"] if latest else 0) != expected:
                    raise ReviewConflict("Снимок изменён в другом окне. Откройте свежую версию.")
                cursor = db.execute(
                    "INSERT INTO revisions(image_id,number,previous_id,complete,created) VALUES(?,?,?,?,?)",
                    (image_id, expected + 1, latest["id"] if latest else None, int(complete),
                     datetime.now(timezone.utc).isoformat()))
                db.executemany(
                    "INSERT INTO review_boxes(revision_id,box_id,prediction_id,source,decision,class_id,"
                    "confidence,x1,y1,x2,y2) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    [(cursor.lastrowid, b["box_id"], b["prediction_id"], b["source"],
                      b["decision"], b["class_id"], b["confidence"], *b["bbox"]) for b in normalized])
                temp.replace(final)
                installed = True
        except BaseException:
            if installed:
                final.unlink(missing_ok=True)
            raise
        finally:
            temp.unlink(missing_ok=True)
        return expected + 1


def render_editor(root, image_id):
    import streamlit as st
    with closing(connect(root)) as db:
        image = db.execute("SELECT * FROM images WHERE id=?", (image_id,)).fetchone()
        if not image:
            st.warning("Снимок не найден.")
            return
        base = root / image["base_path"] if image["base_path"] else None
        if not base or not base.is_file():
            st.warning("Чистая основа недоступна. Доступен только просмотр сохранённого JPEG.")
            return
        rev = _latest(db, image_id)
        if rev:
            boxes = [_box(b) for b in db.execute("SELECT * FROM review_boxes WHERE revision_id=? ORDER BY box_id",
                                                (rev["id"],))]
        else:
            boxes = [_box(b, True) for b in db.execute("SELECT * FROM predictions WHERE image_id=?", (image_id,))]

    @st.cache_resource
    def component():
        folder = Path(__file__).parent / "assets"
        return st.components.v2.component("roadvision_review",
                    html=(folder / "review.html").read_text(encoding="utf-8"),
                    css=(folder / "review.css").read_text(encoding="utf-8"),
                    js=(folder / "review.js").read_text(encoding="utf-8"))

    from io import BytesIO
    data = BytesIO()
    with Image.open(base) as original:
        preview = original.convert("RGB")
        preview.thumbnail((1600, 1600))
        preview.save(data, format="JPEG", quality=86)
    number = rev["number"] if rev else 0
    # Keep one editor mounted per photo. Apply the trigger before the script
    # renders the history, gallery and analytics, so they all see the same version.
    key = f"review-{image_id}"

    def commit():
        command = st.session_state[key]["commit"]
        try:
            saved = save_review(root, image_id, command["version"], command["boxes"],
                                command["complete"], command["restore"])
            if not command["restore"]:
                st.session_state[key + "-saved"] = saved
        except (ValueError, KeyError, TypeError, OSError) as exc:
            st.session_state[key + "-error"] = str(exc)

    error = st.session_state.pop(key + "-error", None)
    component()(data=dict(photo="data:image/jpeg;base64," + base64.b64encode(data.getvalue()).decode(),
                         width=image["width"], height=image["height"], boxes=boxes,
                         complete=bool(rev and rev["complete"]), version=number,
                         saved=st.session_state.pop(key + "-saved", None) == number, error=error,
                         classes=[dict(id=k,label=v.label,color=v.color) for k,v in CLASSES.items()]),
                key=key, on_commit_change=commit)
    if error:
        st.error(error)
