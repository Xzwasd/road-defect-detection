"""Statistics calculation for the RoadVision dashboard."""

from shared.classes import CLASSES
from shared.contracts import ImageResult


REVIEW_CONFIDENCE_THRESHOLD = 0.5


def calculate_metrics(
    results: list[ImageResult],
    confidence_threshold: float | None = 0.5,
    image_filter: str = "Все снимки",
    selected_class_ids: list[int] | None = None,
) -> dict:
    """Calculate statistics for the selected collection."""

    if confidence_threshold is not None and not 0 <= confidence_threshold <= 1:
        raise ValueError(
            "Порог уверенности должен быть от 0 до 1."
        )

    if image_filter not in (
        "Все снимки",
        "С обнаружениями",
        "Без обнаружений",
    ):
        raise ValueError("Неизвестный фильтр снимков.")

    selected_class_ids = set(selected_class_ids or [])

    for class_id in selected_class_ids:
        if class_id not in CLASSES:
            raise ValueError(f"Неизвестный class_id: {class_id}")

    total_processed = len(results)

    selected_results = []
    numbers = {row['output_path']: i for i, row in enumerate(results, 1)}

    # Сначала отбираем снимки.
    for result in results:
        detections = result["detections"]

        if image_filter == "С обнаружениями" and not detections:
            continue

        if image_filter == "Без обнаружений" and detections:
            continue

        # Фильтр классов выбирает снимки,
        # содержащие хотя бы один выбранный класс.
        if selected_class_ids:
            if not detections:
                continue

            if not any(
                detection["class_id"] in selected_class_ids
                for detection in detections
            ):
                continue

        selected_results.append(result)

    total_images = len(selected_results)

    images_with_detections = sum(
        bool(result["detections"])
        for result in selected_results
    )

    images_without_detections = (
        total_images - images_with_detections
    )

    class_counts = {
        class_id: 0
        for class_id in CLASSES
    }

    class_images = {
        class_id: set()
        for class_id in CLASSES
    }

    confidence_bins = [0] * 10

    total_detections = 0
    confidence_sum = 0.0
    scored = 0

    image_details = []
    top_candidates = []
    review_images = []

    for result in selected_results:
        image_number = numbers[result["output_path"]]
        detections = result["detections"]

        image_name = result["image_name"]
        output_path = result["output_path"]

        image_class_counts = {
            class_id: 0
            for class_id in CLASSES
        }

        image_confidence_sum = 0.0
        image_scored = 0

        for detection in detections:
            class_id = detection["class_id"]
            confidence = detection["confidence"]

            if class_id not in class_counts:
                raise ValueError(
                    f"Неизвестный class_id: {class_id}"
                )

            total_detections += 1
            class_counts[class_id] += 1
            image_class_counts[class_id] += 1
            class_images[class_id].add(image_number)

            # Manual and corrected boxes count as objects but have no model score.
            if confidence is None:
                continue
            if not 0 <= confidence <= 1:
                raise ValueError(f"Некорректная уверенность: {confidence}")
            scored += 1
            image_scored += 1
            confidence_sum += confidence
            image_confidence_sum += confidence
            bin_index = min(int(confidence * 10), 9)
            confidence_bins[bin_index] += 1

        found_classes = [
            CLASSES[class_id].label
            for class_id in CLASSES
            if image_class_counts[class_id] > 0
        ]

        image_details.append({
            "№": image_number,
            "Имя фото": image_name,
            "Объектов": len(detections),
            "Найденные типы": (
                ", ".join(found_classes)
                if found_classes
                else "—"
            ),
            "Средняя уверенность": (
                round(
                    image_confidence_sum / image_scored * 100,
                    1,
                )
                if image_scored
                else None
            ),
            "output_path": output_path,
        })

        if detections:
            top_candidates.append({
                "image_name": image_name,
                "image_number": image_number,
                "output_path": output_path,
                "total": len(detections),
                "class_counts": {
                    CLASSES[class_id].label:
                        image_class_counts[class_id]
                    for class_id in CLASSES
                },
            })

        low_confidence_detections = [
            {
                "class_id": detection["class_id"],
                "class_name": CLASSES[
                    detection["class_id"]
                ].label,
                "confidence": detection["confidence"],
            }
            for detection in detections
            if detection["confidence"] is not None and detection["confidence"] < REVIEW_CONFIDENCE_THRESHOLD
        ]

        if low_confidence_detections:
            review_images.append({
                "image_number": image_number,
                "image_name": image_name,
                "output_path": output_path,
                "low_confidence_detections": (
                    low_confidence_detections
                ),
            })

    class_statistics = {}

    for class_id, class_info in CLASSES.items():
        count = class_counts[class_id]

        class_statistics[class_info.label] = {
            "class_id": class_id,
            "count": count,
            "percentage": (
                count / total_detections * 100
                if total_detections
                else 0
            ),
            "images_count": len(class_images[class_id]),
            "color": class_info.color,
        }

    intervals = [
        f"[{i * 10}, {(i + 1) * 10}"
        + ("]" if i == 9 else ")")
        for i in range(10)
    ]

    confidence_distribution = {
        "intervals": intervals,
        "counts": confidence_bins,
        "percentages": [
            count / scored * 100
            if scored
            else 0
            for count in confidence_bins
        ],
    }

    top_images = sorted(
        top_candidates,
        key=lambda image: -image["total"],
    )[:5]

    average_confidence = (
        confidence_sum / scored
        if scored
        else 0
    )

    return {
        "total_processed": total_processed,
        "total_images": total_images,
        "images_with_detections": images_with_detections,
        "images_without_detections": images_without_detections,
        "total_detections": total_detections,
        "scored_detections": scored,
        "class_counts": class_counts,
        "class_statistics": class_statistics,
        "confidence_distribution": confidence_distribution,
        "top_images": top_images,
        "image_details": image_details,
        "average_confidence": average_confidence,
        "confidence_threshold": confidence_threshold,
        "review_images": review_images,
        "selected_results": selected_results,
    }
