from PIL import Image, ImageDraw

from shared.classes import CLASSES
from shared.contracts import Detection


def annotate(image: Image.Image, detections: list[Detection]) -> Image.Image:
    # Called after inference on a fresh decode. The source file stays unchanged.
    draw = ImageDraw.Draw(image)
    stroke = max(3, round(max(image.size) / 360))
    for detection in detections:
        color = CLASSES[detection["class_id"]].color
        draw.rectangle(detection["bbox"], outline=color, width=stroke)
    return image
