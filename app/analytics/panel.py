"""Prepare downloads for the current run and the exact records shown in the panel."""

from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import streamlit as st

from app.activity import working
from app.settings import check_folder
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


def _save_copy(folder, name, data):
    """Keep automatic copies separate from browser downloads, never overwrite a file."""
    if not folder:
        return
    directory = Path(check_folder(folder))
    target = directory / name
    for i in range(10000):
        path = target if not i else target.with_name(f"{target.stem}_{i}{target.suffix}")
        try:
            with path.open("xb") as stream:
                stream.write(data)
            return
        except FileExistsError:
            continue
    raise FileExistsError("Не удалось подобрать свободное имя файла.")


def _save_csv(folder, name, data):
    try:
        _save_copy(folder, name, data)
    except (OSError, ValueError) as error:
        st.session_state.analytics_copy_error = str(error)


def _prepare_zip(records, pdf, directory, folder):
    # Keep large archives on the same disk as the results, outside static serving.
    output = (Path(check_folder(folder)) if folder else
              directory or resolve_image_path(records[0]["output_path"]).parent)
    progress = st.progress(0, text="Сборка архива…")
    try:
        with TemporaryDirectory(dir=output) as temp:
            path = create_zip(records, include_pdf=pdf is not None, pdf_bytes=pdf,
                              progress_callback=progress.progress, destination=temp, run_directory=directory)
            if not folder and path.stat().st_size <= MAX_DOWNLOAD:
                return path.read_bytes()
            target = output / path.name
            if target.exists():
                raise FileExistsError("Архив с таким именем уже существует.")
            path.rename(target)
            return target.read_bytes() if target.stat().st_size <= MAX_DOWNLOAD else target
    finally:
        progress.empty()


@st.dialog("Параметры отчёта")
def _report_dialog(signature, with_zip):
    st.caption("Все поля необязательны. Можно сразу сформировать отчёт.")
    with st.form("report_details", clear_on_submit=True, border=False):
        city = st.text_input("Город", placeholder="Например, Сыктывкар", max_chars=90)
        location = st.text_input("Участок", placeholder="Улица или отрезок дороги", max_chars=160)
        author = st.text_input("Исполнитель", placeholder="Фамилия и инициалы", max_chars=100)
        date = st.date_input("Дата обследования", value=None, format="DD.MM.YYYY",
                             min_value="1900-01-01", max_value="2100-12-31")
        submit, cancel = st.columns([3, 2])
        prepare = submit.form_submit_button("Сформировать", width="stretch", type="primary")
        back = cancel.form_submit_button("Отмена", width="stretch")
    if back:
        st.rerun()
    if prepare:
        metadata = dict(city=city.strip(), location=location.strip(), author=author.strip(),
                        date=date.strftime("%d.%m.%Y") if date else "")
        st.session_state.analytics_report_request = (signature, with_zip, metadata)
        st.rerun()


def render_export(results, metrics, selected):
    state = st.session_state
    mode = st.selectbox("Состав экспорта", MODES, key="analytics_mode")
    records = build_export_records(results, metrics["selected_results"], selected, mode)
    include_pdf = st.checkbox("Добавить PDF в ZIP", key="analytics_include_pdf")
    threshold = metrics["confidence_threshold"]
    run = state.get("run")
    model = getattr(run, "model_name", "YOLO11 nano")
    directory = getattr(run, "output_directory", None)
    if getattr(run, "revision", "model") == "reviewed":
        model += " · с учётом ручной проверки"
    folder = state.get("preferences", {}).get("folder", "")
    signature = (state.analytics_run, mode, include_pdf, folder, model,
                 tuple(r["output_path"] for r in records))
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
    positives = sum(bool(record["detections"]) for record in records)
    st.caption(f"В PDF попадут только снимки с обнаружениями · {positives} из {len(records)}."
               if positives else "Обнаружений нет. PDF будет содержать только сводку.")
    if mode == MODES[1] and len(records) != metrics["total_images"]:
        details = calculate_metrics(results, threshold)["image_details"]
    else:
        details = metrics["image_details"]
    if mode == MODES[2]:
        details = [row for row in details if row["output_path"] in selected]

    stamp = state.analytics_stamp
    csv_name = f"RoadVision_{stamp}.csv"
    csv = summary_csv(details)
    if folder:
        st.caption("Копии экспортируемых файлов сохраняются в выбранной папке.")
        st.text(folder)
    if error := state.pop("analytics_copy_error", None):
        st.error(f"Ошибка сохранения копии CSV. {error}")
    st.download_button("Скачать отчёт CSV", key="rv_csv", data=csv, file_name=csv_name, mime="text/csv",
                       width="stretch", on_click=_save_csv if folder else "ignore",
                       args=(folder, csv_name, csv) if folder else None)
    reviewed = getattr(run, "revision", "model") == "reviewed"
    payload = {"schema_version": 2, "images": records} if reviewed else records
    st.download_button(
        "Скачать JSON с правками" if reviewed else "Скачать исходный JSON",
        data=json.dumps(payload, ensure_ascii=False, indent=2),
        file_name="results-v2.json" if reviewed else "results.json",
        mime="application/json", width="stretch", on_click="ignore",
    )
    left, right = st.columns(2)
    want_pdf = left.button("Подготовить PDF-отчёт", width="stretch")
    want_zip = right.button("Создать ZIP", width="stretch")
    request = state.pop("analytics_report_request", None)
    if want_pdf or (want_zip and include_pdf):
        _report_dialog(signature, want_zip)
        return
    if request and request[0] == signature:
        _, want_zip, metadata = request
        want_pdf = True
        if include_pdf:
            state.pop("analytics_zip", None)
    try:
        if want_pdf:
            with working("Формируем PDF-отчёт…"):
                state.analytics_pdf = create_pdf(
                    records, confidence_threshold=threshold, model_name=model, run_directory=directory,
                    total_run_images=len(results), metadata=metadata,
                )
                if not want_zip:
                    _save_copy(folder, f"RoadVision_Отчёт_{stamp}.pdf", state.analytics_pdf)
        if want_zip:
            pdf = state.get("analytics_pdf") if include_pdf else None
            with working("Готовим файлы для экспорта…"):
                state.analytics_zip = _prepare_zip(records, pdf, directory, folder)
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
            right.info(f"Архив сохранён на диске · {archive}")
        else:
            right.download_button("Скачать ZIP", data=archive, file_name=f"RoadVision_{stamp}.zip",
                                  mime="application/zip", width="stretch", on_click="ignore")
