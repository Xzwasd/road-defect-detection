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
    run = state.get("run")
    run_id = (results[0]["output_path"] if results else None, threshold,
              getattr(run, "revision", "model"), tuple(getattr(run, "revision_numbers", ())))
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


def _chart(fig, kind, *, interactive=False):
    key = f"analytics_{kind}_chart"
    options = {}
    if interactive:
        key += f"_{state.analytics_chart_version}"
        options = dict(on_select=lambda: _chart_click(key, kind), selection_mode="points")
    st.plotly_chart(fig, key=key, width="stretch", theme=None,
                    config={"displayModeBar": False, "scrollZoom": False}, **options)


def _render_metrics(metrics):
    n = metrics["total_images"]
    with st.container(horizontal=True, key="rv_metrics"):
        st.metric("Обработано" if n == metrics["total_processed"] else "В выборке",
                  n, icon=":material/photo_library:")
        for label, count, icon in (
            ("С обнаружениями", metrics["images_with_detections"], "report_problem"),
            ("Без обнаружений", metrics["images_without_detections"], "check_circle"),
        ):
            st.metric(label, count, icon=f":material/{icon}:", delta=f"{count / n if n else 0:.1%}",
                      delta_color="off", delta_arrow="off")
        st.metric("Всего объектов", metrics["total_detections"], icon=":material/center_focus_strong:")


def _heading(title, caption):
    st.html(f'<div class="rv-chart-title"><h3>{title}</h3><span>{caption}</span></div>')


def _render_charts(metrics):
    if not metrics["total_images"]:
        st.info("В этой выборке нет снимков.")
        return
    with st.container(horizontal=True, key="rv_charts"):
        with st.container(key="rv_types"):
            _heading("Обнаружения по типам", "Выберите полосу для фильтрации снимков"
                     if metrics["total_detections"] else "По всей текущей выборке")
            if metrics["total_detections"]:
                _chart(plot_detections_by_class(metrics["class_statistics"]), "class", interactive=True)
            else:
                st.html('<div class="rv-no-data">В этой выборке нет обнаруженных объектов.</div>')
        with st.container(key="rv_ratio"):
            _heading("Доля снимков с дефектами", "По всей текущей выборке")
            _chart(plot_detection_ratio({
                "with_detections": metrics["images_with_detections"],
                "without_detections": metrics["images_without_detections"],
                "total": metrics["total_images"],
            }), "ratio")
        if metrics["total_detections"]:
            with st.container(key="rv_confidence"):
                _heading("Уверенность модели", "Количество объектов по интервалам уверенности")
                if metrics["scored_detections"]:
                    _chart(plot_confidence_distribution(metrics["confidence_distribution"]), "confidence")
                else:
                    st.caption("Нет оценок модели")
            with st.container(key="rv_top"):
                _heading("Снимки с наибольшим числом объектов", "Нажмите на полосу для детализации")
                _chart(plot_top_images(metrics["top_images"]), "top", interactive=True)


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
    count = len(state.analytics_selected)
    with st.popover(f"Снимки для экспорта · выбрано {count}", icon=":material/checklist:",
                    key="rv_picker", width="stretch"):
        left, right = st.columns(2)
        left.button("Выбрать все на странице", on_click=_select_page,
                    args=(rows["output_path"].tolist(),), width="stretch")
        right.button("Снять все отметки", on_click=_clear_selected, width="stretch")
        with st.container(height=260, border=False, key="rv_choices"):
            _photo_choices(rows, focus)


def _photo_choices(rows, focus):
    for _, row in rows.iterrows():
        path = row["output_path"]
        key = f"analytics_select_{path}"
        # The set is authoritative, even when a page of checkboxes is unmounted.
        state[key] = path in state.analytics_selected
        label = f"№{row['№']} · {row['Имя фото']} · объектов {row['Объектов']}"
        st.checkbox(("→ " if path == focus else "") + label, key=key,
                    on_change=_select_one, args=(path, key))


def _clear_focus():
    state.analytics_focus = None


def render_dashboard(results: list[ImageResult]) -> None:
    run = state.get("run")
    threshold = getattr(run, "confidence", 0.5)
    _start_run(results, threshold)
    with st.container(horizontal=True, vertical_alignment="center"):
        st.markdown("## Аналитика")
        st.button("Сбросить", key="analytics_reset", on_click=_reset_filters,
                  icon=":material/restart_alt:")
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
    threshold_text = f"{threshold:.0%}" if threshold is not None else "неизвестен"
    st.caption(f"В выборке: {n} из {len(results)} снимков · Порог уверенности модели: {threshold_text}")
    if metrics["scored_detections"]:
        st.caption(f'Средняя уверенность модели — {metrics["average_confidence"]:.1%} · '
                   f'Объектов с оценкой — {metrics["scored_detections"]}')
    _render_metrics(metrics)
    _render_charts(metrics)
    _render_review(metrics["review_images"])
    _render_details(metrics["image_details"])
    with st.expander("Экспорт", icon=":material/download:", key="rv_export"):
        render_export(results, metrics, state.analytics_selected)
