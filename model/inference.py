"""Offline inference only. Never resolve weights by a downloadable model name."""
import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
from threading import Lock

from PIL import Image

from shared.classes import CLASSES, validate_classes
from shared.contracts import Detection, ROOT

WEIGHTS = Path(__file__).resolve().parent / "weights"


def configuration():
    try:
        config = json.loads((WEIGHTS / "model_config.json").read_text(encoding="utf-8"))
        validate_classes(config["classes"])
        return config
    except (OSError, KeyError, ValueError) as error:
        raise ValueError(f"Проверьте model/weights/model_config.json. {error}") from error


def weight_files():
    """Only show local checkpoints. Do not load models while building the menu."""
    return sorted((p.name for p in WEIGHTS.glob("*.pt") if p.is_file() and not p.is_symlink()),
                  key=lambda name: (name != "best.pt", name.casefold()))


def model_config(name):
    if name not in weight_files():
        raise FileNotFoundError(f"Нет файла {name} в model/weights. Проверьте настройки.")
    cfg = configuration()
    if name == "best.pt":
        if cfg["weights_file"] != name or not cfg.get("weights_sha256"):
            raise ValueError("Проверьте конфигурацию best.pt.")
        return cfg
    # Extra local weights may override the inference parameters via <stem>.json.
    path = (WEIGHTS / name).with_suffix(".json")
    extra = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    if not isinstance(extra, dict) or extra.get("weights_file", name) != name:
        raise ValueError(f"Проверьте описание модели {path.name}.")
    if "classes" in extra:
        validate_classes(extra["classes"])
    return {**cfg, "weights_file": name, "model_name": Path(name).stem,
            "weights_sha256": None, **extra}


class Detector:
    def __init__(self, name="best.pt"):
        cfg = model_config(name)
        path = WEIGHTS / name
        if cfg.get("weights_sha256"):
            with path.open("rb") as source:
                checksum = hashlib.file_digest(source, "sha256").hexdigest()
            if checksum != cfg["weights_sha256"]:
                raise ValueError(f"Контрольная сумма {name} не совпадает с конфигурацией.")
        self.weights_file = name
        self.model_name = f"{cfg['model_name']} ({name})"

        os.environ.update(YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false",
                          YOLO_CONFIG_DIR=str(ROOT / ".roadvision"))
        import torch
        from ultralytics import YOLO

        self.model = YOLO(str(path), task="detect")
        if self.model.task != "detect":
            raise ValueError("Нужна модель обнаружения объектов YOLO.")
        validate_classes(self.model.names)
        self.lock = Lock()
        self.params = dict(imgsz=cfg["imgsz"], iou=cfg["nms_iou"],
                           device=0 if torch.cuda.is_available() else "cpu",
                           verbose=False, save=False)

    def predict(self, image: Image.Image, confidence: float) -> list[Detection]:
        if not isinstance(image, Image.Image) or not 0 <= confidence <= 1:
            raise ValueError("Нужно изображение и значение уверенности от 0 до 1.")
        with self.lock:
            prediction = self.model.predict(source=image, conf=confidence, **self.params)[0]
            boxes = prediction.boxes.cpu()
        return [
            Detection(class_id=int(label), class_name=CLASSES[int(label)].name,
                      confidence=float(score), bbox=coords)
            for coords, label, score in zip(
                boxes.xyxy.tolist(), boxes.cls.tolist(), boxes.conf.tolist(), strict=True
            )
        ]


@lru_cache(maxsize=1)
def _load_detector(name, revision) -> Detector:
    return Detector(name)


def get_detector(name="best.pt") -> Detector:
    if name not in weight_files():
        raise FileNotFoundError(f"Нет файла {name} в model/weights. Проверьте настройки.")
    path = WEIGHTS / name
    files = [path, WEIGHTS / "model_config.json"]
    if name != "best.pt":
        files.append(path.with_suffix(".json"))
    revision = tuple((p.stat().st_mtime_ns, p.stat().st_size) if p.is_file() else None
                     for p in files)
    return _load_detector(name, revision)
