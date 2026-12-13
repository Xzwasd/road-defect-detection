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


class Detector:
    def __init__(self):
        cfg = configuration()
        path = WEIGHTS / "best.pt"
        if cfg["weights_file"] != path.name or not path.is_file():
            raise FileNotFoundError("Не найден файл model/weights/best.pt.")
        if hashlib.sha256(path.read_bytes()).hexdigest() != cfg["weights_sha256"]:
            raise ValueError("Контрольная сумма best.pt не совпадает с конфигурацией.")

        os.environ.update(YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false",
                          YOLO_CONFIG_DIR=str(ROOT / ".roadvision"))
        import torch
        from ultralytics import YOLO

        self.model = YOLO(str(path), task="detect")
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
def get_detector() -> Detector:
    return Detector()
