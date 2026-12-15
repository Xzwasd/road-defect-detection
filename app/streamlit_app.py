"""RoadVision entry point: python -m streamlit run app/streamlit_app.py."""
from html import escape
from pathlib import Path
import sys

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.activity import working
from app.analytics import render_dashboard
from app.gallery import show_gallery
from app.settings import check_folder, show_header
from app.pipeline import process
from app.uploader import choose_folder, from_uploads
from model.inference import configuration, get_detector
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


def upload():
    files = state.get(f"file_{state.generation}")
    select(None)
    if files:
        try:
            select(from_uploads((file.name, file.getvalue()) for file in files))
        except ValueError as error:
            state.notice = str(error)


def clear_queue():
    state.generation += 1
    select(None)


def pick_folder():
    try:
        folder = choose_folder()
        if folder:
            state.generation += 1
            select(folder)
    except (ValueError, RuntimeError, OSError) as error:
        state.notice = str(error)


def main():
    st.set_page_config(page_title="RoadVision", page_icon=ASSETS / "roadvision.svg", layout="wide")
    if "generation" not in state:
        state.generation = 0
        select(None)
    st.html(ASSETS / "styles.css")
    show_header(header())
    preferences = state.preferences
    if not state.run:
        hero()(key="intro")
    try:
        default = round(100 * configuration()["confidence"])
    except (ValueError, KeyError) as error:
        st.error(f"Ошибка конфигурации модели. {error}")
        return
    with st.container(key="imports"):
        st.html('<div class="rv-label">Загрузка фотографий</div>')
        left, right = st.columns([3.5, 1])
        left.file_uploader("Фотографии, папка или ZIP", type=["jpg", "jpeg", "png", "zip"],
                           key=f"file_{state.generation}", label_visibility="collapsed",
                           on_change=upload, accept_multiple_files=True, max_upload_size=512)
        right.button("Выбрать папку", key="folder", on_click=pick_folder, width="stretch")
        if state.notice:
            st.warning(state.notice)
        if state.source or state.get(f"file_{state.generation}"):
            with st.container(horizontal=True, vertical_alignment="center"):
                if state.source:
                    st.html(f'<div class="rv-hint">{escape(state.source.label)} · '
                            f'Фотографий в очереди — {len(state.source.items)}</div>')
                st.button("Очистить очередь", type="tertiary", on_click=clear_queue)
        controls, start = st.columns([3.5, 1], vertical_alignment="center")
        threshold = controls.slider("Порог уверенности", 1, 100, default, format="%d%%",
                                    key="threshold") / 100
        label = "Обработать повторно" if state.run else "Обработать"
        launch = start.button(label, type="primary", width="stretch", disabled=not state.source)
        if state.run and threshold != state.run.confidence:
            st.caption(f"Показаны результаты при пороге {state.run.confidence:.0%}. "
                       "Запустите обработку повторно, чтобы применить новое значение.")
        if state.run and preferences["model"] != state.run.weights_file:
            st.caption(f"Снимки обработаны моделью {state.run.model_name}. "
                       "Для смены модели повторите обработку.")
        if launch:
            with working("Ищем дефекты на снимках…"):
                bar = st.progress(0, text="Загрузка локальной модели…")

                def update(i, total):
                    bar.progress(i / total, text=f"Обработано {i} из {total}")

                try:
                    folder = check_folder(preferences["folder"])
                    detector = get_detector(preferences["model"])
                    state.run = process(state.source, detector, threshold, update, save_folder=folder)
                except Exception as error:
                    st.error(f"Не удалось выполнить обработку. {error}")
                else:
                    st.rerun()
                finally:
                    bar.empty()

    if state.run:
        run = state.run
        if run.errors:
            with st.expander(f"Пропущено файлов — {len(run.errors)}", expanded=not run.results):
                for error in run.errors:
                    st.html(f'<div class="rv-hint">{escape(error)}</div>')
        if run.results:
            show_gallery(run)
            with st.container(key="resultsbox"):
                render_dashboard(run.results)


if __name__ == "__main__":
    main()
