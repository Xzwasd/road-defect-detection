"""The single palette for predictions, the UI and dashboard."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Defect:
    name: str
    label: str
    color: str


CLASSES = {
    0: Defect("longitudinal crack", "Продольные трещины", "#56AEF5"),
    1: Defect("transverse crack", "Поперечные трещины", "#4368F6"),
    2: Defect("alligator crack", "Сетчатые трещины", "#8A6DF8"),
    3: Defect("other corruption", "Другие повреждения", "#8E8E93"),
    4: Defect("Pothole", "Ямы", "#E27EC9"),
}


def validate_classes(names):
    if {int(k): v for k, v in names.items()} != {k: v.name for k, v in CLASSES.items()}:
        raise ValueError("Классы модели не совпадают со справочником RoadVision.")
