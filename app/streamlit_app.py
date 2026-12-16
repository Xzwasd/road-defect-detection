"""RoadVision entry point: python -m streamlit run app/streamlit_app.py."""
from datetime import datetime
from functools import partial
from html import escape
from pathlib import Path
import sys

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.activity import show_activity
from app.settings import check_folder, show_header
from app.analytics import render_dashboard
from app.gallery import show_gallery
from app import history
from app.pipeline import active_job, cancel, launch, manifest, previews, saved_source
from app.uploader import from_uploads
from model.inference import get_detector, model_config
from shared.contracts import ROOT

ASSETS = ROOT / "app" / "assets"
state = st.session_state


def asset(name):
    return (ASSETS / name).read_text(encoding="utf-8")


@st.cache_resource
def header():
    return st.components.v2.component("roadvision_header", html=asset("header.html"),
                                      js=asset("header.js"), isolate_styles=False)


@st.cache_resource
def hero():
    return st.components.v2.component("roadvision_hero", html=asset("hero.html"),
                                      isolate_styles=False)


def select(source):
    state.source = source
    state.run = None
    state.notice = ""
    state.open_id = None
    state.survey_id = None
    state.pop("view_key",None)


def clear_queue():
    state.generation += 1
    select(None)


def upload():
    files = state.get(f"file_{state.generation}")
    select(None)
    if files:
        try:
            select(from_uploads((file.name, file.getvalue()) for file in files))
        except ValueError as error:
            state.notice = str(error)


def open_run(rid):
    row = history.current(ROOT, rid)
    if row is None:
        return
    clear_queue()
    state.job = active_job(ROOT, rid)
    if state.job:
        st.query_params["job"] = rid
        return
    state.open_id = rid
    state.survey_id = row["survey_id"]
    state.source = saved_source(ROOT, row)
    if state.source and len(state.source.items) < row["total"]:
        state.notice = "Повторно будут обработаны только сохранённые снимки."


@st.cache_resource
def initialize():
    history.init(ROOT)
    history.recover(ROOT)
    for row in history.list_runs(ROOT):
        if (row["status"] == "interrupted" and
                not (history.output_directory(ROOT, row) / "results.json").exists()):
            try:
                manifest(ROOT,row["id"])
            except OSError:
                pass
    return True


@st.fragment(run_every=0.4)
def progress():
    job = state.get("job")
    if not job:
        return
    row = history.current(ROOT, job[0])
    if row is None:
        state.job = None
        st.query_params.pop("job", None)
        clear_queue()
        st.rerun()
    done = row["saved"] + row["skipped"]
    message = history.STATUSES[row["status"]]
    if row["status"] == "stopping":
        message = "Останавливаем обработку…"
    st.progress(done / row["total"], text=f'{message} · {row["current"] or "Подготовка"}')
    st.caption(f'Сохранено: {row["saved"]} из {row["total"]} · Пропущено: {row["skipped"]} · В очереди или в работе: {row["total"]-done}')
    if row["status"] in history.ACTIVE:
        if st.button("Отменить обработку", disabled=job[2].is_set(), key="cancel_"+job[0]):
            cancel(ROOT, job)
            st.rerun(scope="fragment")
        return
    state.job = None
    if "job" in st.query_params:
        del st.query_params["job"]
    if state.source is None:
        open_run(job[0])
    else:
        state.open_id, state.survey_id = job[:2]
    state.pop("view_key",None)
    st.rerun()


def history_panel(busy):
    panel = st.expander("История", key="rv_history", on_change="rerun")
    if not panel.open:
        return
    with panel:
        col1, col2, col3 = st.columns(3)
        query = col1.text_input("Название, адрес или заметка", key="history_query").casefold().strip()
        period = col2.date_input("Период", value=(), key="history_dates", format="DD.MM.YYYY")
        status = col3.selectbox("Статус", ["Все", *history.STATUSES.values()], key="history_status")
        rows = history.list_runs(ROOT)
        known={row["id"] for row in rows}|{Path(row["imported_from"]).parent.name for row in rows if row["imported_from"]}
        old=[p for p in (ROOT/"outputs").glob("*/results.json") if p.parent.name not in known]
        if old:
            legacy=st.selectbox("Старые результаты (только просмотр)",old,format_func=lambda p:p.parent.name)
            if st.button("Импортировать", disabled=busy):
                try:
                    open_run(history.import_legacy(ROOT, legacy))
                    st.rerun()
                except (ValueError,OSError,KeyError,TypeError) as error:
                    st.error(f"Не удалось импортировать: {error}")
        matches = []
        for row in rows:
            if query not in " ".join((row["title"], row["address"], row["note"])).casefold():
                continue
            if status != "Все" and history.STATUSES[row["status"]] != status:
                continue
            day = datetime.fromisoformat(row["started"]).astimezone().date()
            if period and not period[0] <= day <= period[-1]:
                continue
            matches.append(row["id"])
        if not matches:
            st.caption("Обследований по этим условиям нет.")
            return

        page_size = 10
        pages = (len(matches) + page_size - 1) // page_size
        filters = (query, period, status)
        if state.get("history_filters") != filters:
            state.history_filters = filters
            state.history_page = 1
        start = 0
        if pages > 1:
            state.history_page = min(state.get("history_page", 1), pages)
            page = st.number_input("Страница истории", 1, pages, key="history_page")
            start = (page - 1) * page_size
            st.caption(f"Показано {start + 1}–{min(start + page_size, len(matches))} из {len(matches)}")
        for row in history.surveys(ROOT, matches[start:start + page_size]):
            rid = row["id"]
            stamp = datetime.fromisoformat(row["started"]).astimezone()
            confidence = f'{row["confidence"]:.0%}' if row["confidence"] is not None else "неизвестен"
            model = row["model_name"] or row["weights_file"] or "Модель неизвестна"
            status_text = history.STATUSES[row["status"]]
            st.text(f'{stamp:%d.%m.%Y %H:%M:%S} · {row["title"]} · {row["address"] or "Адрес не указан"}')
            st.caption(f'{status_text} · запуск {rid[:8]} · {model} · порог {confidence}')
            st.caption(f'Сохранено {row["saved"]} из {row["total"]} · пропущено {row["skipped"]} · '
                       f'с обнаружениями модели {row["detected"]} · проверено {row["checked"]} из {row["saved"]}')
            if row["status"] in history.ACTIVE:
                if not busy and active_job(ROOT, row["id"]):
                    if st.button("Показать обработку", key="attach_" + row["id"]):
                        open_run(row["id"])
                        st.rerun()
                continue
            left,middle,right=st.columns(3)
            if left.button("Открыть",key="open_"+rid, disabled=busy):
                open_run(rid)
                st.rerun()
            with middle.popover("Название / адрес / заметка", key="edit_" + rid):
                st.caption("Эти поля общие для всех запусков обследования.")
                with st.form("meta_"+rid):
                    title=st.text_input("Название",row["title"])
                    address=st.text_input("Адрес",row["address"])
                    note=st.text_area("Заметка",row["note"])
                    if st.form_submit_button("Сохранить"):
                        history.metadata(ROOT,row["survey_id"],title,address,note)
                        st.rerun()
            with right.popover("Удалить", key="remove_" + rid):
                st.write("Будут удалены запись запуска, локальные копии снимков и правки. Исходные файлы сохранятся.")
                if row["save_folder"]:
                    st.caption("Файлы в выбранной папке сохранения останутся на диске.")
                if st.button("Подтвердить удаление", key="delete_"+rid, disabled=busy):
                    try:
                        history.remove(ROOT,rid)
                        if state.get("open_id")==rid:
                            clear_queue()
                        st.rerun()
                    except (OSError,ValueError) as error:
                        st.error(str(error))


def result_panel(rid):
    from app.review import render_editor, review_summary
    row = history.current(ROOT,rid)
    if row is None:
        return
    status=history.STATUSES[row["status"]]
    remainder=row["total"]-row["saved"]-row["skipped"]
    st.info(f'{status}. Сохранено {row["saved"]} из {row["total"]}; пропущено {row["skipped"]}; не обработано {remainder}.')
    if row["error"]:
        st.error(row["error"])
    reviewed=st.radio("Версия результата",("Предсказания YOLO","С учётом правок"),horizontal=True,key="mode_"+rid)=="С учётом правок"
    entries = review_summary(ROOT, rid)
    numbers = tuple(item["number"] for item in entries.values()) if reviewed else ()
    key = (rid, reviewed, numbers)
    if state.get("view_key") != key:
        state.run = previews(ROOT, row, reviewed, previous=state.run)
        state.view_key = key
    run = state.run
    st.caption(f"Модель — {run.model_name}")
    if run.errors:
        with st.expander(f"Ошибки или недоступные фото: {len(run.errors)}",expanded=not run.results):
            for error in run.errors:
                st.text(error)
    if not run.results:
        return
    gallery_request=show_gallery(run)
    if isinstance(gallery_request,str) and gallery_request in run.image_ids:
        state["photo_"+rid]=gallery_request
        state["editor_open_"+rid]=True
    checked = sum(bool(entries[image_id]["complete"]) for image_id in run.image_ids)
    st.caption(f"Проверено снимков: {checked} из {len(run.image_ids)}")
    with st.expander("Проверить рамки", expanded=state.get("editor_open_"+rid,False)):
        selected = st.selectbox("Снимок", run.image_ids, key="photo_" + rid,
                                format_func=lambda id: f"{entries[id]['ordinal']}. {entries[id]['name']}")
        render_editor(ROOT, selected)
    with st.container(key="resultsbox"):
        render_dashboard(run.results)


def main():
    st.set_page_config(page_title="RoadVision", page_icon=ASSETS / "roadvision.svg", layout="wide")
    initialize()
    if "open_id" not in state:
        state.generation = 0
        select(None)
        if rid := st.query_params.get("job"):
            open_run(rid)
            if not state.get("job"):
                del st.query_params["job"]
    st.html(ASSETS / "styles.css")
    show_header(header())
    preferences = state.preferences
    busy = bool(state.get("job"))
    history_panel(busy)
    if not state.open_id:
        hero()(key="intro")
    try:
        model = preferences["model"]
        cfg = model_config(model)
        default = round(100 * cfg["confidence"])
    except (OSError, ValueError, KeyError) as error:
        st.error(f"Ошибка конфигурации модели. {error}")
        cfg, default = None, 25
    with st.container(key="imports"):
        st.html('<div class="rv-label">Загрузка фотографий</div>')
        st.file_uploader(
            "Фотографии, папка или ZIP", type=["jpg", "jpeg", "png", "zip"],
            key=f"file_{state.generation}", label_visibility="collapsed", width="stretch",
            on_change=upload, accept_multiple_files=True, max_upload_size=512, disabled=busy,
        )
        if state.notice:
            st.warning(state.notice)
        if state.source or state.open_id or state.get(f"file_{state.generation}"):
            with st.container(horizontal=True, vertical_alignment="center"):
                if state.source:
                    st.html(f'<div class="rv-hint">{escape(state.source.label)} · '
                            f'Фотографий в очереди — {len(state.source.items)}</div>')
                st.button("Очистить очередь", type="tertiary", on_click=clear_queue, disabled=busy)
        st.caption("Снимки и чистые копии хранятся локально для повторного просмотра и правок.")
        controls, start = st.columns([3.5, 1], vertical_alignment="center")
        threshold = controls.slider("Порог уверенности", 1, 100, default, format="%d%%",
                                    key="threshold", disabled=busy) / 100
        label = "Обработать повторно" if state.survey_id and state.source else "Обработать"
        if start.button(label, type="primary", width="stretch",
                        disabled=busy or not state.source or not cfg):
            try:
                folder = check_folder(preferences["folder"])
                settings = dict(cfg, model_name=f"{cfg['model_name']} ({model})")
                state.job = launch(state.source, partial(get_detector, model), threshold, settings,
                                   survey_id=state.survey_id, save_folder=folder)
            except (OSError, ValueError, RuntimeError) as error:
                st.error(f"Не удалось запустить обработку. {error}")
            else:
                st.query_params["job"] = state.job[0]
                st.rerun()
        if state.run and state.source and not busy:
            if threshold != state.run.confidence or model != state.run.weights_file:
                st.caption("Для применения новых настроек повторите обработку.")
    if busy:
        show_activity("Ищем дефекты на снимках…")
        progress()
    elif state.open_id:
        result_panel(state.open_id)


if __name__ == "__main__":
    main()
