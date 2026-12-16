"""Preferences for the local RoadVision installation."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import streamlit as st

from app.uploader import pick_directory
from model.inference import weight_files
from shared.contracts import ROOT

SETTINGS = ROOT / ".roadvision" / "preferences.json"


def read_settings(path=SETTINGS):
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(values, dict):
            raise ValueError
    except (OSError, ValueError):
        values = {}
    return {
        "theme": values.get("theme") if values.get("theme") in ("dark", "light") else None,
        "model": values.get("model") if isinstance(values.get("model"), str) else "best.pt",
        "folder": values.get("folder") if isinstance(values.get("folder"), str) else "",
    }


def check_folder(value):
    if not value.strip():
        return ""
    folder = Path(value.strip()).expanduser()
    if not folder.is_absolute() or not folder.is_dir():
        raise ValueError("Укажите полный путь к существующей папке.")
    folder = folder.resolve()
    if folder.is_relative_to((ROOT / "app" / "static").resolve()):
        raise ValueError("Выберите папку вне общедоступного каталога app/static.")
    with NamedTemporaryFile(dir=folder):
        pass
    return str(folder)


def write_settings(values, path=SETTINGS):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as handle:
        temp = Path(handle.name)
        json.dump(values, handle, ensure_ascii=False, indent=2)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _browse():
    try:
        chosen = pick_directory()
        if chosen:
            st.session_state.pref_folder = str(chosen)
    except (OSError, RuntimeError) as error:
        st.session_state.pref_error = str(error)


@st.dialog("Настройки", width="large")
def settings_dialog(show_history):
    general, history_tab = st.tabs(["Общие", "История"], key="rv_settings_tabs", on_change="rerun")
    with general:
        _preferences()
    if history_tab.open:
        with history_tab:
            show_history()


def _preferences():
    dark = st.toggle("Тёмная тема", key="pref_dark")
    models = weight_files()
    if not models:
        st.error("Добавьте веса модели в model/weights.")
        return
    model = st.selectbox("Модель", models, key="pref_model")
    st.caption("Локальные веса из model/weights. Смена модели действует со следующей обработки.")
    left, right = st.columns([3, 1], vertical_alignment="bottom")
    folder = left.text_input("Папка сохранения", key="pref_folder", placeholder=str(ROOT / "outputs"))
    right.button("Обзор…", on_click=_browse, width="stretch")
    st.caption("Оставьте поле пустым для стандартной папки outputs. "
               "В выбранную папку также сохраняются копии экспортированных файлов.")
    if message := st.session_state.pop("pref_error", None):
        st.error(message)
    cancel, save = st.columns(2)
    if cancel.button("Отмена", width="stretch"):
        st.rerun()
    if save.button("Сохранить", type="primary", width="stretch"):
        try:
            values = dict(theme="dark" if dark else "light", model=model, folder=check_folder(folder))
            write_settings(values)
        except (ValueError, OSError) as error:
            st.error(f"Не удалось сохранить настройки. {error}")
            return
        st.session_state.preferences = values
        st.rerun()


def show_header(component, show_history):
    state = st.session_state
    if "preferences" not in state:
        state.preferences = read_settings()
    event = component(key="brand", data={"theme": state.preferences["theme"]},
                      on_settings_change=lambda: None)
    if event.settings:
        state.pref_folder = state.preferences["folder"]
        state.pref_dark = event.settings == "dark"
        if state.preferences["model"] in weight_files():
            state.pref_model = state.preferences["model"]
        else:
            state.pop("pref_model", None)
        settings_dialog(show_history)
