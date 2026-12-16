"""JSON-compatible data sent to render_dashboard."""
from pathlib import Path
from typing import NotRequired, TypedDict

ROOT = Path(__file__).resolve().parents[1]


class Detection(TypedDict):
    class_id: int
    class_name: str
    confidence: float | None
    box_id: NotRequired[str]
    prediction_id: NotRequired[str | None]
    source: NotRequired[str]
    decision: NotRequired[str]
    bbox: list[float]  # x1, y1, x2, y2 in oriented output pixels


class ImageResult(TypedDict):
    image_name: str
    output_path: str
    detections: list[Detection]
    image_id: NotRequired[str]
    revision: NotRequired[int]
