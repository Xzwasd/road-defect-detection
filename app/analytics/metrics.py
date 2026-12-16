
"""Statistics calculation for the RoadVision dashboard."""

from shared.classes import CLASSES
from shared.contracts import ImageResult


def calculate_metrics(
    results: list[ImageResult],
    confidence_threshold: float = 0.5,
) -> dict:
    """Calculate image and defect statistics without modifying input data."""

    if not 0 <= confidence_threshold <= 1:
        raise ValueError("Порог уверенности должен быть от 0 до 1.")

    total_images = len(results)
    images_with_detections = 0
    images_without_detections = 0
    total_detections = 0

    class_counts = {
        class_id: 0
        for class_id in CLASSES
    }

    confidence_sum = 0.0
    scored_detections = 0
    review_images = []

    for result in results:
        detections = result["detections"]

        if not detections:
            images_without_detections += 1
            continue

        images_with_detections += 1
        low_confidence_detections = []

        for detection in detections:
            class_id = detection["class_id"]
            confidence = detection["confidence"]

            if class_id not in class_counts:
                raise ValueError(
                    f"Неизвестный class_id: {class_id}"
                )

            total_detections += 1
            class_counts[class_id] += 1
            if confidence is not None:
                confidence_sum += confidence
                scored_detections += 1

            if confidence is not None and confidence < confidence_threshold:
                low_confidence_detections.append({
                    "class_id": class_id,
                    "class_name": CLASSES[class_id].label,
                    "confidence": confidence,
                })

        if low_confidence_detections:
            review_images.append({
                "image_name": result["image_name"],
                "output_path": result["output_path"],
                "low_confidence_detections": low_confidence_detections,
            })

    average_confidence = (
        confidence_sum / scored_detections
        if scored_detections > 0
        else 0.0
    )

    return {
        "total_images": total_images,
        "images_with_detections": images_with_detections,
        "images_without_detections": images_without_detections,
        "total_detections": total_detections,
        "class_counts": class_counts,
        "average_confidence": average_confidence,
        "scored_detections": scored_detections,
        "confidence_threshold": confidence_threshold,
        "review_images": review_images,
    }
