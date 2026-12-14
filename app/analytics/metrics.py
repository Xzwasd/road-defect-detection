"""Statistics calculation for the RoadVision dashboard."""

from shared.classes import CLASSES
from shared.contracts import ImageResult

REVIEW_CONFIDENCE_THRESHOLD = 0.5

def calculate_metrics(
    results: list[ImageResult],
    confidence_threshold: float = 0.5,
) -> dict:
    """Calculate image and detection statistics."""

    if not 0 <= confidence_threshold <= 1:
        raise ValueError("Порог уверенности должен быть от 0 до 1.")

    total_processed = len(results)

    # Аналитика учитывает все обработанные снимки.
    selected_results = list(results)

    total_images = len(selected_results)

    images_with_detections = sum(
        bool(result["detections"])
        for result in selected_results
    )

    images_without_detections = (
        total_images - images_with_detections
    )

    # Инициализация статистики по всем классам.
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

    image_details = []
    top_candidates = []

    # Обрабатываем каждый снимок.
    for image_number, result in enumerate(
        selected_results,
        start=1,
    ):
        detections = result["detections"]

        image_name = result["image_name"]

        image_class_counts = {
            class_id: 0
            for class_id in CLASSES
        }

        for detection in detections:
            class_id = detection["class_id"]
            confidence = float(detection["confidence"])

            if class_id not in class_counts:
                raise ValueError(
                    f"Неизвестный class_id: {class_id}"
                )

            if not 0 <= confidence <= 1:
                raise ValueError(
                    f"Некорректная уверенность: {confidence}"
                )

            total_detections += 1
            confidence_sum += confidence

            class_counts[class_id] += 1
            image_class_counts[class_id] += 1

            class_images[class_id].add(image_number)

            # Интервалы по 10 процентных пунктов.
            bin_index = min(int(confidence * 10), 9)
            confidence_bins[bin_index] += 1

        # Данные для детализации.
        image_details.append({
            "№": image_number,
            "Имя файла": image_name,
            "Объектов": len(detections),
            **{
                CLASSES[class_id].label: count
                for class_id, count in image_class_counts.items()
            },
        })

        # Данные для топ-5.
        if detections:
            top_candidates.append({
                "image_name": image_name,
                "image_number": image_number,
                "total": len(detections),
                "class_counts": {
                    CLASSES[class_id].label: count
                    for class_id, count in image_class_counts.items()
                },
            })

    # Статистика по классам.
    class_statistics = {}

    for class_id, class_info in CLASSES.items():
        count = class_counts[class_id]

        class_statistics[class_info.label] = {
            "count": count,
            "percentage": (
                count / total_detections * 100
                if total_detections else 0
            ),
            "images_count": len(class_images[class_id]),
        }

    # Распределение уверенности.
    intervals = [
        f"[{i * 10}, {(i + 1) * 10}"
        + ("]" if i == 9 else ")")
        for i in range(10)
    ]

    confidence_distribution = {
        "intervals": intervals,
        "counts": confidence_bins,
        "percentages": [
            count / total_detections * 100
            if total_detections else 0
            for count in confidence_bins
        ],
    }

    # Сортировка топ-5.
    # Python сохраняет исходный порядок при равенстве.
    top_images = sorted(
        top_candidates,
        key=lambda image: -image["total"],
    )[:5]

    average_confidence = (
        confidence_sum / total_detections
        if total_detections else 0
    )

    # Снимки с обнаружениями ниже порога.
    review_images = []

    for result in selected_results:
        low_confidence_detections = []

        for detection in result["detections"]:
            if detection["confidence"] < REVIEW_CONFIDENCE_THRESHOLD:
                class_id = detection["class_id"]

                low_confidence_detections.append({
                    "class_id": class_id,
                    "class_name": CLASSES[class_id].label,
                    "confidence": detection["confidence"],
                })

        if low_confidence_detections:
            review_images.append({
                "image_name": result["image_name"],
                "output_path": result["output_path"],
                "low_confidence_detections": (
                    low_confidence_detections
                ),
            })

    return {
        "total_processed": total_processed,
        "total_images": total_images,
        "images_with_detections": images_with_detections,
        "images_without_detections": images_without_detections,
        "total_detections": total_detections,
        "class_counts": class_counts,
        "class_statistics": class_statistics,
        "confidence_distribution": confidence_distribution,
        "top_images": top_images,
        "image_details": image_details,
        "average_confidence": average_confidence,
        "confidence_threshold": confidence_threshold,
        "review_images": review_images,
    }
