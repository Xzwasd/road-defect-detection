"""RoadVision analytics dashboard."""

import pandas as pd
import streamlit as st

from shared.classes import CLASSES
from shared.contracts import ImageResult
from .charts import (
    plot_confidence_distribution, plot_detection_ratio,
    plot_detections_by_class, plot_top_images,
)
from .metrics import calculate_metrics
from .panel import MODES, render_export

PAGE_SIZE = 25
FILTER_OPTIONS = ["Все снимки", "С обнаружениями", "Без обнаружений"]
CLASS_LABELS = {CLASSES[i].label: i for i in (4, 2, 0, 1, 3)}
SORT_OPTIONS = ["№", "Имя фото", "Объектов", "Средняя уверенность"]
state = st.session_state


def _page_one():
    state.analytics_page = 1
    state.analytics_focus = None


def _reset_filters():
    state.analytics_mode = MODES[0]
    state.analytics_filter = FILTER_OPTIONS[0]
    state.analytics_classes = []
    state.analytics_search = ""
    state.analytics_sort = SORT_OPTIONS[0]
    state.analytics_sort_direction = "По возрастанию"
    state.analytics_selected = set()
    state.analytics_chart_version += 1
    _page_one()


def _start_run(results, threshold):
    # The pipeline creates a unique output directory on every inference run.
    run_id = (results[0]["output_path"] if results else None, threshold)
    if state.get("analytics_run") != run_id:
        for key in list(state):
            if key.startswith("analytics_"):
                del state[key]
        state.analytics_run = run_id
        state.analytics_chart_version = 0
        state.analytics_details = False
        _reset_filters()


def _filter_changed():
    if state.analytics_filter == "Без обнаружений":
        state.analytics_classes = []
    _page_one()


def _classes_changed():
    if state.analytics_classes:
        state.analytics_filter = "С обнаружениями"
    _page_one()


def _chart_click(key, kind):
    """Consume one click before Streamlit instantiates the filters again."""
    points = state[key]["selection"]["points"]
    if not points or not points[-1].get("customdata"):
        return
    value = points[-1]["customdata"][0]
    # Remount the selection widget so clicking the same bar toggles it again.
    state.analytics_chart_version += 1
    if kind == "class":
        label = CLASSES[int(value)].label
        labels = list(state.analytics_classes)
        if label in labels:
            labels.remove(label)
        else:
            labels.append(label)
        state.analytics_classes = labels
        _classes_changed()
    else:
        state.analytics_details = True
        state.analytics_search = ""
        state.analytics_focus = value


def _interactive_chart(fig, kind):
    key = f"analytics_{kind}_chart_{state.analytics_chart_version}"
    st.plotly_chart(fig, key=key, on_select=lambda: _chart_click(key, kind),
                    selection_mode="points", width="stretch")


def _render_charts(metrics):
    left, right = st.columns(2)
    with left:
        st.markdown("### Обнаружения по типам")
        _interactive_chart(plot_detections_by_class(metrics["class_statistics"]), "class")
    with right:
        st.markdown("### Снимки по наличию обнаружений")
        if metrics["total_images"]:
            st.plotly_chart(plot_detection_ratio({
                "with_detections": metrics["images_with_detections"],
                "without_detections": metrics["images_without_detections"],
                "total": metrics["total_images"],
            }), key="analytics_ratio_chart")
        else:
            st.info("В этой выборке нет снимков.")
    left, right = st.columns(2)
    with left:
        st.markdown("### Уверенность модели")
        if metrics["total_detections"]:
            st.plotly_chart(plot_confidence_distribution(metrics["confidence_distribution"]),
                            key="analytics_confidence_chart")
        else:
            st.info("В этой выборке нет обнаруженных объектов.")
    with right:
        st.markdown("### Снимки с наибольшим числом объектов")
        if metrics["top_images"]:
            _interactive_chart(plot_top_images(metrics["top_images"]), "top")
        else:
            st.info("В этой выборке нет обнаруженных объектов.")


def _render_review(images):
    with st.expander(f"Снимки для проверки · {len(images)}"):
        st.caption("Показаны обнаружения с уверенностью ниже 50% после применения порога модели.")
        if not images:
            st.write("Снимков для дополнительной проверки нет.")
        for image in images:
            items = ", ".join(
                f"{box['class_name']} {box['confidence']:.1%}"
                for box in image["low_confidence_detections"]
            )
            st.text(f"№{image['image_number']} · {image['image_name']} — {items}")


def _toggle_details():
    state.analytics_details = not state.analytics_details


def _select_one(path, key):
    if state[key]:
        state.analytics_selected.add(path)
    else:
        state.analytics_selected.discard(path)


def _select_page(paths):
    state.analytics_selected.update(paths)


def _clear_selected():
    state.analytics_selected = set()


def _ordered_details(details, query, sort_by, descending):
    df = pd.DataFrame(details)
    if query:
        df = df[df["Имя фото"].str.contains(query, case=False, na=False, regex=False)]
    return df.sort_values(sort_by, ascending=not descending, na_position="last",
                          kind="stable").reset_index(drop=True)


def _render_details(details):
    st.markdown("### Детализация по снимкам")
    st.button("Закрыть детализацию" if state.analytics_details else "Открыть детализацию",
              key="analytics_toggle", on_click=_toggle_details, width="stretch")
    if not state.analytics_details:
        return
    if not details:
        st.info("Нет снимков для отображения.")
        return

    query = st.text_input("Поиск по имени фотографии", key="analytics_search",
                          on_change=_page_one, placeholder="Введите имя файла")
    left, right = st.columns([3, 2])
    sort_by = left.selectbox("Сортировка", SORT_OPTIONS, key="analytics_sort",
                             on_change=_page_one)
    direction = right.selectbox("Порядок", ["По возрастанию", "По убыванию"],
                                key="analytics_sort_direction", on_change=_page_one)
    df = _ordered_details(details, query, sort_by, direction == "По убыванию")
    if df.empty:
        st.info("По запросу ничего не найдено.")
        return
    pages = (len(df) + PAGE_SIZE - 1) // PAGE_SIZE
    focus = state.analytics_focus
    matches = df.index[df["output_path"] == focus]
    if len(matches):
        state.analytics_page = int(matches[0]) // PAGE_SIZE + 1
    state.analytics_page = min(state.get("analytics_page", 1), pages)
    page = st.number_input("Страница", min_value=1, max_value=pages,
                           key="analytics_page", on_change=_clear_focus)
    start = (page - 1) * PAGE_SIZE
    rows = df.iloc[start:start + PAGE_SIZE]
    st.caption(f"Показано {len(rows)} из {len(df)} снимков. Страница {page} из {pages}.")
    if len(matches):
        row = df.iloc[matches[0]]
        st.text(f"Выбран снимок №{row['№']} · {row['Имя фото']} · объектов {row['Объектов']}")
        st.button("Снять выбор снимка", on_click=_clear_focus, key="analytics_clear_focus")

    display = rows.drop(columns="output_path").copy()
    display["Средняя уверенность"] = display["Средняя уверенность"].map(
        lambda value: "—" if pd.isna(value) else f"{value:.1f}%"
    )
    if len(matches):
        display.insert(0, "Выбор на графике", ["→" if path == focus else "" for path in rows["output_path"]])
    # A native table follows the browser theme instantly, including sticky headers.
    table = display.to_html(index=False, border=0, escape=True, classes="rv-details")
    st.html(f'<div class="rv-table" tabindex="0" role="region" '
            f'aria-label="Детализация по снимкам">{table}</div>')
    st.markdown("**Отметьте фотографии для отдельного экспорта**")
    left, right = st.columns(2)
    left.button("Выбрать все на странице", on_click=_select_page,
                args=(rows["output_path"].tolist(),), width="stretch")
    right.button("Снять все отметки", on_click=_clear_selected, width="stretch")
    for _, row in rows.iterrows():
        path = row["output_path"]
        key = f"analytics_select_{path}"
        # The set is authoritative, even when a page of checkboxes is unmounted.
        state[key] = path in state.analytics_selected
        label = f"№{row['№']} · {row['Имя фото']} · объектов {row['Объектов']}"
        st.checkbox(("→ " if path == focus else "") + label, key=key,
                    on_change=_select_one, args=(path, key))
    st.caption(f"Выбрано для экспорта: {len(state.analytics_selected)}")


def _clear_focus():
    state.analytics_focus = None


def render_dashboard(results: list[ImageResult]) -> None:
    run = state.get("run")
    threshold = getattr(run, "confidence", 0.5)
    _start_run(results, threshold)
    st.markdown("## Аналитика")
    st.button("Сбросить", key="analytics_reset", on_click=_reset_filters)
    left, right = st.columns(2)
    image_filter = left.selectbox("Снимки", FILTER_OPTIONS, key="analytics_filter",
                                  on_change=_filter_changed)
    labels = right.multiselect("Типы дефектов", list(CLASS_LABELS), key="analytics_classes",
                               disabled=image_filter == "Без обнаружений",
                               on_change=_classes_changed, placeholder="Все типы")
    if labels:
        st.info("Включены все объекты на выбранных снимках.")
    metrics = calculate_metrics(results, threshold, image_filter,
                                [CLASS_LABELS[label] for label in labels])
    state.analytics_selected.intersection_update(
        row["output_path"] for row in metrics["selected_results"]
    )
    n = metrics["total_images"]
    st.caption(f"В выборке: {n} из {len(results)} снимков · Порог уверенности модели: {threshold:.0%}")
    columns = st.columns(4)
    columns[0].metric("Обработано" if n == len(results) else "В выборке", n)
    for col, label, count in (
        (columns[1], "С обнаружениями", metrics["images_with_detections"]),
        (columns[2], "Без обнаружений", metrics["images_without_detections"]),
    ):
        col.metric(label, f"{count} · {count / n if n else 0:.1%}")
    columns[3].metric("Обнаружено объектов", metrics["total_detections"])
    _render_charts(metrics)
    _render_review(metrics["review_images"])
    _render_details(metrics["image_details"])
    st.divider()
    render_export(results, metrics, state.analytics_selected)
