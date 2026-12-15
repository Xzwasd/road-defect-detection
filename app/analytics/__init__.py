
"""RoadVision analytics dashboard."""

import pandas as pd
import streamlit as st

from shared.classes import CLASSES
from shared.contracts import ImageResult

from .metrics import calculate_metrics
from .charts import (
    plot_detections_by_class,
    plot_detection_ratio,
    plot_confidence_distribution,
    plot_top_images,
)


PAGE_SIZE = 25
FILTER_OPTIONS = [
    "Все снимки",
    "С обнаружениями",
    "Без обнаружений",
]

CLASS_LABELS = {
    class_info.label: class_id
    for class_id, class_info in CLASSES.items()
}


def _initialize_state():
    """Initialize analytics session state."""

    defaults = {
        "analytics_filter": "Все снимки",
        "analytics_classes": [],
        "analytics_search": "",
        "analytics_sort": "№",
        "analytics_sort_desc": False,
        "analytics_page": 1,
        "analytics_selected": set(),
        "analytics_focus": None,
    }

    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _reset_filters():
    """Reset filters and table selection."""

    st.session_state["analytics_filter"] = "Все снимки"
    st.session_state["analytics_classes"] = []
    st.session_state["analytics_search"] = ""
    st.session_state["analytics_page"] = 1
    st.session_state["analytics_selected"] = set()
    st.session_state["analytics_focus"] = None


def _get_chart_selection(event):
    """Read selected class IDs from Plotly selection."""

    try:
        points = event.selection.points
    except (AttributeError, TypeError):
        return set()

    selected = set()

    for point in points:
        customdata = point.get("customdata")

        if customdata:
            try:
                class_id = int(customdata[0])
                if class_id in CLASSES:
                    selected.add(class_id)
            except (TypeError, ValueError, IndexError):
                continue

    return selected


def _get_top_image_selection(event):
    """Read selected image path from the top images chart."""

    try:
        points = event.selection.points
    except (AttributeError, TypeError):
        return None

    for point in points:
        customdata = point.get("customdata")

        if customdata and customdata[0]:
            return customdata[0]

    return None


def _render_metrics(metrics):
    """Render the four main indicators."""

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


def _render_charts(metrics):
    """Render analytics charts."""

    left_col, right_col = st.columns(2)

    with left_col:
        st.markdown("### Обнаружения по типам")

        class_event = st.plotly_chart(
            plot_detections_by_class(
                metrics["class_statistics"]
            ),
            use_container_width=True,
            key="analytics_class_chart",
            on_select="rerun",
            selection_mode="points",
        )

    with right_col:
        st.markdown("### Снимки по наличию обнаружений")

        st.plotly_chart(
            plot_detection_ratio({
                "with_detections": metrics["images_with_detections"],
                "without_detections": metrics["images_without_detections"],
                "total": metrics["total_images"],
            }),
            use_container_width=True,
            key="analytics_ratio_chart",
        )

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
            top_event = st.plotly_chart(
                plot_top_images(metrics["top_images"]),
                use_container_width=True,
                key="analytics_top_images_chart",
                on_select="rerun",
                selection_mode="points",
            )

            selected_path = _get_top_image_selection(top_event)

            if selected_path:
                st.session_state["analytics_focus"] = selected_path
        else:
            st.info("Нет снимков с обнаруженными объектами.")

    return class_event


def _render_details(metrics):
    """Render searchable, sortable and paginated image details."""

    st.markdown("### Детализация по снимкам")

    if "show_details" not in st.session_state:
        st.session_state["show_details"] = False

    button_label = (
        "Закрыть детализацию"
        if st.session_state["show_details"]
        else "Открыть детализацию"
    )

    if st.button(button_label, use_container_width=True):
        st.session_state["show_details"] = (
            not st.session_state["show_details"]
        )

    if not st.session_state["show_details"]:
        return

    details = metrics["image_details"]

    if not details:
        st.info("Нет снимков для отображения.")
        return

    df = pd.DataFrame(details)

    available_paths = set(df["output_path"])
    st.session_state["analytics_selected"] &= available_paths

    search = st.text_input(
        "Поиск по имени фотографии",
        key="analytics_search",
        placeholder="Введите имя файла...",
    )

    if search:
        df = df[
            df["Имя фото"].str.contains(
                search,
                case=False,
                na=False,
            )
        ]

    sort_options = [
        "№",
        "Имя фото",
        "Объектов",
        "Средняя уверенность",
    ]

    sort_col, direction_col = st.columns([3, 1])

    with sort_col:
        sort_by = st.selectbox(
            "Сортировка",
            sort_options,
            key="analytics_sort",
        )

    with direction_col:
        descending = st.selectbox(
            "Порядок",
            ["По возрастанию", "По убыванию"],
            key="analytics_sort_direction",
        )

    df = df.sort_values(
        sort_by,
        ascending=descending == "По возрастанию",
        na_position="last",
    )

    total_rows = len(df)
    total_pages = max(
        1,
        (total_rows + PAGE_SIZE - 1) // PAGE_SIZE,
    )

    st.session_state["analytics_page"] = min(
        st.session_state["analytics_page"],
        total_pages,
    )

    page = st.number_input(
        "Страница",
        min_value=1,
        max_value=total_pages,
        value=st.session_state["analytics_page"],
        step=1,
        key="analytics_page_input",
    )

    st.session_state["analytics_page"] = page

    start = (page - 1) * PAGE_SIZE
    page_df = df.iloc[start:start + PAGE_SIZE].copy()

    st.caption(
        f"Показано {len(page_df)} из {total_rows} снимков. "
        f"Страница {page} из {total_pages}."
    )

    st.markdown("**Отметьте фотографии для отдельного экспорта:**")

    for _, row in page_df.iterrows():
        output_path = row["output_path"]
        checkbox_key = f"analytics_select_{output_path}"

        checked = st.checkbox(
            f'{row["Имя фото"]} · {row["Объектов"]} объектов',
            value=output_path in st.session_state[
                "analytics_selected"
            ],
            key=checkbox_key,
        )

        if checked:
            st.session_state["analytics_selected"].add(output_path)
        else:
            st.session_state["analytics_selected"].discard(output_path)

    display_columns = [
        "№",
        "Имя фото",
        "Объектов",
        "Найденные типы",
        "Средняя уверенность",
    ]

    st.dataframe(
        page_df[display_columns],
        use_container_width=True,
        hide_index=True,
    )

    st.caption(
        f"Выбрано для экспорта: "
        f"{len(st.session_state['analytics_selected'])}"
    )

    col1, col2 = st.columns(2)

    with col1:
        if st.button(
            "Выбрать все на странице",
            use_container_width=True,
        ):
            st.session_state["analytics_selected"].update(
                page_df["output_path"]
            )
            st.rerun()

    with col2:
        if st.button(
            "Снять все отметки",
            use_container_width=True,
        ):
            st.session_state["analytics_selected"].clear()
            st.rerun()


@st.cache_data(show_spinner="Формируем PDF-отчёт...")
def _generate_pdf(records, confidence_threshold, total_images):
    from .report import create_pdf

    return create_pdf(
        records=records,
        confidence_threshold=confidence_threshold,
        model_name="RoadVision",
        total_run_images=total_images,
    )


def _render_export(metrics):
    """Export all image details or selected images as CSV and PDF."""

    st.markdown("### Экспорт")

    all_details = metrics["image_details"]
    selected_paths = st.session_state["analytics_selected"]

    if selected_paths:
        export_details = [
            row
            for row in all_details
            if row["output_path"] in selected_paths
        ]
        export_name = "roadvision_selected"

        st.caption(
            f"Экспорт выбранных фотографий: "
            f"{len(export_details)} из {len(all_details)}."
        )
    else:
        export_details = all_details
        export_name = "roadvision_all"

        st.caption(
            f"Экспорт всех обработанных фотографий: "
            f"{len(export_details)}."
        )

    if not export_details:
        st.info("Нет данных для экспорта.")
        return

    export_df = pd.DataFrame(export_details).drop(
        columns=["output_path"],
        errors="ignore",
    )

    export_df = export_df.replace("—", "")

    if "Средняя уверенность" in export_df.columns:
        export_df["Средняя уверенность"] = export_df[
            "Средняя уверенность"
        ].apply(
            lambda value: (
                f"{float(value):.1f}".replace(".", ",")
                if pd.notna(value) and str(value).strip() != ""
                else ""
            )
        )

    csv_data = export_df.to_csv(
        index=False,
        sep=";",
    ).encode("utf-8-sig")

    st.download_button(
        "Скачать отчёт CSV",
        data=csv_data,
        file_name=f"{export_name}.csv",
        mime="text/csv",
        use_container_width=True,
    )

    if st.button(
        "Подготовить PDF-отчёт",
        use_container_width=True,
    ):
        run_state = st.session_state.get("run")
        confidence_threshold = getattr(
            run_state,
            "confidence",
            0.5,
        )

        with st.spinner("Формируем PDF-отчёт..."):
            pdf_data = _generate_pdf(
                records=export_details,
                confidence_threshold=confidence_threshold,
                total_images=metrics.get("total_images", 0),
            )

            st.session_state["analytics_pdf"] = pdf_data
            st.session_state["analytics_pdf_name"] = (
                f"{export_name}.pdf"
            )

    if "analytics_pdf" in st.session_state:
        st.download_button(
            "Скачать отчёт PDF",
            data=st.session_state["analytics_pdf"],
            file_name=st.session_state.get(
                "analytics_pdf_name",
                "roadvision_report.pdf",
            ),
            mime="application/pdf",
            use_container_width=True,
        )


def render_dashboard(results: list[ImageResult]) -> None:
    """Render analytics below the processed images gallery."""

    _initialize_state()

    run_state = st.session_state.get("run")

    confidence_threshold = (
        getattr(run_state, "confidence", 0.5)
        if run_state is not None
        else 0.5
    )

    st.divider()
    st.markdown("## Аналитика")
    st.caption(f"Всего обработано фотографий: {len(results)}")

    if st.button(
        "Сбросить",
        key="analytics_reset",
        use_container_width=False,
    ):
        _reset_filters()
        st.rerun()

    filter_col, class_col = st.columns(2)

    with filter_col:
        image_filter = st.selectbox(
            "Снимки",
            FILTER_OPTIONS,
            key="analytics_filter",
        )

    with class_col:
        selected_labels = st.multiselect(
            "Типы дефектов",
            options=list(CLASS_LABELS.keys()),
            key="analytics_classes",
            disabled=image_filter == "Без обнаружений",
        )

    selected_class_ids = [
        CLASS_LABELS[label]
        for label in selected_labels
    ]

    if image_filter == "Без обнаружений" and selected_labels:
        st.session_state["analytics_classes"] = []
        selected_labels = []
        selected_class_ids = []

    if selected_class_ids and image_filter == "Все снимки":
        st.session_state["analytics_filter"] = "С обнаружениями"
        image_filter = "С обнаружениями"

    if selected_class_ids:
        st.info("Включены все объекты на выбранных снимках.")

    metrics = calculate_metrics(
        results,
        confidence_threshold=confidence_threshold,
        image_filter=image_filter,
        selected_class_ids=selected_class_ids,
    )

    available_paths = {
        result["output_path"]
        for result in metrics["selected_results"]
    }
    st.session_state["analytics_selected"] &= available_paths

    st.caption(
        f"В выборке: {metrics['total_images']} из {len(results)} снимков"
    )
    st.caption(
        f"Порог уверенности модели: {confidence_threshold * 100:.0f}%"
    )

    _render_metrics(metrics)

    st.divider()

    class_event = _render_charts(metrics)
    chart_class_ids = _get_chart_selection(class_event)

    if chart_class_ids:
        current_ids = set(selected_class_ids)

        if chart_class_ids != current_ids:
            st.session_state["analytics_classes"] = [
                CLASSES[class_id].label
                for class_id in CLASSES
                if class_id in chart_class_ids
            ]
            st.session_state["analytics_filter"] = "С обнаружениями"
            st.rerun()

    focused_path = st.session_state.get("analytics_focus")

    if focused_path:
        focused_row = next(
            (
                row
                for row in metrics["image_details"]
                if row["output_path"] == focused_path
            ),
            None,
        )

        if focused_row:
            st.info(
                f"Выбран снимок: {focused_row['Имя фото']}. "
                f"Количество объектов: {focused_row['Объектов']}."
            )

            if st.button(
                "Снять выбор снимка",
                key="analytics_clear_focus",
            ):
                st.session_state["analytics_focus"] = None
                st.rerun()

    st.divider()
    _render_details(metrics)

    st.divider()
    _render_export(metrics)
