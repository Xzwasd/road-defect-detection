
"""RoadVision analytics dashboard."""

import streamlit as st

from shared.classes import CLASSES
from shared.contracts import ImageResult
from .metrics import calculate_metrics


def render_dashboard(results: list[ImageResult]) -> None:
    """Render analytics for all successfully processed images."""

    # Получаем порог из текущего запуска.
    run_state = st.session_state.get("run")
    confidence_threshold = (
        getattr(run_state, "confidence", 0.5)
        if run_state is not None
        else 0.5
    )

    # Рассчитываем статистику по переданным результатам.
    metrics = calculate_metrics(
        results,
        confidence_threshold=0.0 if confidence_threshold is None else confidence_threshold,
    )

    st.markdown("## Аналитика")

    # Основные показатели.
    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Обработано снимков",
        metrics["total_images"],
    )
    col2.metric(
        "Снимки с дефектами",
        metrics["images_with_detections"],
    )
    col3.metric(
        "Снимки без дефектов",
        metrics["images_without_detections"],
    )
    col4.metric(
        "Всего обнаружений",
        metrics["total_detections"],
    )

    st.divider()

    # Распределение дефектов по классам.
    st.markdown("### Распределение дефектов")

    chart_data = {
        CLASSES[class_id].label: count
        for class_id, count in metrics["class_counts"].items()
    }

    st.bar_chart(chart_data)

    # Средняя уверенность модели.
    st.markdown("### Уверенность модели")

    st.metric(
        "Средняя уверенность",
        f'{metrics["average_confidence"] * 100:.1f}%' if metrics["scored_detections"] else "Нет оценок модели",
    )

    st.caption(
        "Порог уверенности текущего запуска: " +
        (f'{confidence_threshold * 100:.1f}%' if confidence_threshold is not None else "неизвестен") +
        f' · Объектов с оценкой: {metrics["scored_detections"]}'
    )

    # Снимки, требующие дополнительной проверки.
    st.markdown("### Снимки для проверки")

    review_images = metrics["review_images"]

    if not review_images:
        st.success("Снимков с низкой уверенностью не обнаружено.")
    else:
        st.warning(
            f"Найдено снимков для проверки: {len(review_images)}"
        )

        for index, image in enumerate(review_images, start=1):
            with st.expander(
                f'{index}. {image["image_name"]}'
            ):
                st.caption(
                    f'Путь: {image["output_path"]}'
                )

                for detection in image["low_confidence_detections"]:
                    st.write(
                        f'{detection["class_name"]}: '
                        f'{detection["confidence"] * 100:.1f}%'
                    )

