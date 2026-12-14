
"""RoadVision analytics dashboard."""

import streamlit as st

from shared.contracts import ImageResult

from .metrics import calculate_metrics
from .charts import (
    plot_detections_by_class,
    plot_detection_ratio,
    plot_confidence_distribution,
    plot_top_images,
)


def render_dashboard(results: list[ImageResult]) -> None:
    """Render analytics below the processed images gallery."""

    total_processed = len(results)

    run_state = st.session_state.get("run")
    confidence_threshold = (
        getattr(run_state, "confidence", 0.5)
        if run_state is not None
        else 0.5
    )

    st.divider()

    # Заголовок аналитики.
    st.markdown("## Аналитика")
    st.caption(
        f"Всего обработано фотографий: {total_processed}"
    )

    # Расчёт статистики.
    metrics = calculate_metrics(
        results,
        confidence_threshold=confidence_threshold,
    )

    total = metrics["total_images"]
    with_detections = metrics["images_with_detections"]
    without_detections = metrics["images_without_detections"]
    detections = metrics["total_detections"]

    with_percentage = (
        with_detections / total * 100 if total else 0
    )
    without_percentage = (
        without_detections / total * 100 if total else 0
    )

    st.caption(
        f"Всего фотографий в аналитике: {total}"
    )

    st.caption(
        f"Порог уверенности модели: "
        f"{confidence_threshold * 100:.0f}%"
    )

    # Четыре основных показателя.
    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Обработано", total)

    col2.metric(
        "С обнаружениями",
        f"{with_detections} · {with_percentage:.1f}%",
    )

    col3.metric(
        "Без обнаружений",
        f"{without_detections} · {without_percentage:.1f}%",
    )

    col4.metric("Обнаружено объектов", detections)

    st.divider()

    # Первый ряд графиков.
    left_col, right_col = st.columns(2)

    with left_col:
        st.markdown("### Обнаружения по типам")

        st.plotly_chart(
            plot_detections_by_class(
                metrics["class_statistics"]
            ),
            use_container_width=True,
            key="analytics_class_chart",
        )

    with right_col:
        st.markdown("### Снимки по наличию обнаружений")

        st.plotly_chart(
            plot_detection_ratio({
                "with_detections": with_detections,
                "without_detections": without_detections,
                "total": total,
            }),
            use_container_width=True,
            key="analytics_ratio_chart",
        )

    # Второй ряд графиков.
    left_col, right_col = st.columns(2)

    with left_col:
        st.markdown("### Уверенность модели")

        st.plotly_chart(
            plot_confidence_distribution(
                metrics["confidence_distribution"]
            ),
            use_container_width=True,
            key="analytics_confidence_chart",
        )

    with right_col:
        st.markdown("### Снимки с наибольшим числом объектов")

        if metrics["top_images"]:
            st.plotly_chart(
                plot_top_images(metrics["top_images"]),
                use_container_width=True,
                key="analytics_top_images_chart",
            )
        else:
            st.info(
                "Нет снимков с обнаруженными объектами."
            )

    st.divider()

    # Детализация по снимкам.
    with st.expander("Детализация по снимкам"):
        image_details = metrics["image_details"]

        if not image_details:
            st.info("Нет снимков для отображения.")
        else:
            st.dataframe(
                image_details,
                use_container_width=True,
                hide_index=True,
            )

    # Экспорт.
    st.markdown("### Экспорт")

    export_col1, export_col2 = st.columns(2)

    with export_col1:
        st.button(
            "Создать ZIP",
            disabled=True,
            use_container_width=True,
            key="analytics_zip",
        )

    with export_col2:
        st.button(
            "Создать PDF",
            disabled=True,
            use_container_width=True,
            key="analytics_pdf",
        )
