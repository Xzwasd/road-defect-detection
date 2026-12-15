"""Prepare downloads for the current run and the exact records shown in the panel."""

from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import streamlit as st

from shared.contracts import ROOT
from .exports import (
    build_export_records, count_export_detections, create_zip,
    resolve_image_path, safe_csv_value,
)
from .metrics import calculate_metrics
from .report import create_pdf

MODES = ["Текущая выборка", "Все обработанные фотографии", "Отмеченные снимки"]
MAX_DOWNLOAD = 64 * 1024**2


def summary_csv(details):
    table = pd.DataFrame(details).drop(columns="output_path")
    table["Имя фото"] = table["Имя фото"].map(safe_csv_value)
    return table.to_csv(index=False, sep=";", decimal=",", float_format="%.1f",
                        na_rep="").encode("utf-8-sig")


def _prepare_zip(records, pdf):
    # Keep large archives on the same disk as the results, outside static serving.
    output = resolve_image_path(records[0]["output_path"]).parent
    progress = st.progress(0, text="Сборка архива…")
    try:
        with TemporaryDirectory(dir=output) as temp:
            path = create_zip(records, include_pdf=pdf is not None, pdf_bytes=pdf,
                              progress_callback=progress.progress, destination=temp)
            if path.stat().st_size <= MAX_DOWNLOAD:
                return path.read_bytes()
            target = output / path.name
            if target.exists():
                raise FileExistsError("Архив с таким именем уже существует.")
            return path.rename(target)
    finally:
        progress.empty()


def render_export(results, metrics, selected):
    st.markdown("### Экспорт")
    state = st.session_state
    mode = st.radio("Состав экспорта", MODES, horizontal=True, key="analytics_mode")
    records = build_export_records(results, metrics["selected_results"], selected, mode)
    include_pdf = st.checkbox("Добавить PDF в ZIP", key="analytics_include_pdf")
    threshold = metrics["confidence_threshold"]
    signature = (state.analytics_run, mode, include_pdf, tuple(r["output_path"] for r in records))
    if state.get("analytics_signature") != signature:
        state.analytics_signature = signature
        state.pop("analytics_pdf", None)
        state.pop("analytics_zip", None)
        state.analytics_stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

    if not records:
        st.info("Для экспорта отметьте снимки в детализации или измените выборку.")
        return

    st.caption(f"В экспорт войдут {len(records)} из {len(results)} фото · "
               f"объектов {count_export_detections(records)}")
    if mode == MODES[1] and len(records) != metrics["total_images"]:
        details = calculate_metrics(results, threshold)["image_details"]
    else:
        details = metrics["image_details"]
    if mode == MODES[2]:
        details = [row for row in details if row["output_path"] in selected]

    stamp = state.analytics_stamp
    st.download_button("Скачать отчёт CSV", data=summary_csv(details),
                       file_name=f"RoadVision_{stamp}.csv", mime="text/csv",
                       width="stretch", on_click="ignore")
    left, right = st.columns(2)
    want_pdf = left.button("Подготовить PDF-отчёт", width="stretch")
    want_zip = right.button("Создать ZIP", width="stretch")
    try:
        if want_pdf or (want_zip and include_pdf and "analytics_pdf" not in state):
            with st.spinner("Формируем PDF-отчёт…"):
                state.analytics_pdf = create_pdf(
                    records, confidence_threshold=threshold, model_name="YOLO11 nano",
                    total_run_images=len(results),
                )
        if want_zip:
            state.analytics_zip = _prepare_zip(records, state.get("analytics_pdf") if include_pdf else None)
    except Exception as error:
        state.pop("analytics_pdf", None)
        state.pop("analytics_zip", None)
        st.error(f"Не удалось подготовить экспорт. {error} Проверьте файлы и повторите обработку.")
        return

    if "analytics_pdf" in state:
        left.download_button("Скачать отчёт PDF", data=state.analytics_pdf,
                             file_name=f"RoadVision_Отчёт_{stamp}.pdf", mime="application/pdf",
                             width="stretch", on_click="ignore")
    if "analytics_zip" in state:
        archive = state.analytics_zip
        if isinstance(archive, Path):
            right.info(f"Большой архив сохранён в папке результатов · {archive.relative_to(ROOT)}")
        else:
            right.download_button("Скачать ZIP", data=archive, file_name=f"RoadVision_{stamp}.zip",
                                  mime="application/zip", width="stretch", on_click="ignore")
