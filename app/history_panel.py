"""Saved analyses in Settings. Query detailed counters only for the current page."""
from datetime import datetime
from html import escape
from pathlib import Path

import streamlit as st

from app import history
from app.pipeline import active_job

PAGE_SIZE = 10


def _legacy(root, rows, busy, open_run):
    known = {row["id"] for row in rows}
    known.update(Path(row["imported_from"]).parent.name for row in rows if row["imported_from"])
    old = sorted(p for p in (root / "outputs").glob("*/results.json") if p.parent.name not in known)
    if not old:
        return
    with st.expander("Импортировать старые результаты"):
        st.caption("Импорт создаст копию снимков для просмотра. Редактировать рамки без оригиналов нельзя.")
        path = st.selectbox("Папка с результатами", old, format_func=lambda p: p.parent.name)
        if st.button("Импортировать и открыть", disabled=busy):
            try:
                open_run(history.import_legacy(root, path))
            except (ValueError, OSError, KeyError, TypeError) as error:
                st.error(f"Не удалось импортировать. {error}")
            else:
                st.rerun()


def _page(rows):
    search, dates, statuses = st.columns([1.4, 1.1, 1])
    query = search.text_input("Поиск", placeholder="Название, адрес или заметка",
                              key="history_query").casefold().strip()
    period = dates.date_input("Период", value=(), key="history_dates", format="DD.MM.YYYY")
    status = statuses.selectbox("Статус обработки", ["Все", *history.STATUSES.values()],
                                key="history_status")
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

    state = st.session_state
    filters = (query, period, status)
    if state.get("history_filters") != filters:
        state.history_filters = filters
        state.history_page = 1
    pages = (len(matches) + PAGE_SIZE - 1) // PAGE_SIZE
    if pages <= 1:
        return matches
    state.history_page = min(state.get("history_page", 1), pages)
    page = st.number_input("Страница истории", 1, pages, key="history_page")
    start = (page - 1) * PAGE_SIZE
    st.caption(f"Показано {start + 1}–{min(start + PAGE_SIZE, len(matches))} из {len(matches)}")
    return matches[start:start + PAGE_SIZE]


def _summary(row):
    stamp = datetime.fromisoformat(row["started"]).astimezone()
    model = row["model_name"] or row["weights_file"] or "Модель неизвестна"
    threshold = f'{row["confidence"]:.0%}' if row["confidence"] is not None else "неизвестен"
    status = history.STATUSES[row["status"]]
    detail = " · ".join(escape(row[k]) for k in ("address", "note") if row[k])
    saved = row["saved"]
    progress = "Только просмотр" if row["imported_from"] else f'{row["checked"]} из {saved}'
    st.html(f"""
        <div class="rv-history">
          <div class="rv-history-title"><strong>{escape(row["title"])}</strong>
            <span>{status}</span></div>
          {f'<div class="rv-location">{detail}</div>' if detail else ''}
          <div class="rv-history-meta">{stamp:%d.%m.%Y в %H:%M:%S} · {escape(model)} · порог {threshold}</div>
          <div class="rv-history-counts">
            <div>Обработано фото<b>{saved} из {row["total"]}</b></div>
            <div>С дефектами по модели<b>{row["detected"]}</b></div>
            <div>Проверено вручную<b>{progress}</b></div>
          </div>
        </div>
    """)
    if row["skipped"]:
        st.caption(f'Не удалось обработать {row["skipped"]} фото. Подробности в результатах.')


def _actions(root, row, busy, open_run, clear_queue):
    rid = row["id"]
    if row["status"] in history.ACTIVE:
        if not busy and active_job(root, rid):
            if st.button("Показать обработку", key="attach_" + rid):
                open_run(rid)
                st.rerun()
        return
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        if st.button("Открыть результаты", key="open_" + rid, disabled=busy,
                     icon=":material/photo_library:"):
            open_run(rid)
            st.rerun()
        if row["saved"] > row["checked"] and not row["imported_from"]:
            label = "Продолжить проверку" if row["reviewed"] else "Проверить рамки"
            if st.button(label, key="resume_" + rid, disabled=busy, icon=":material/fact_check:"):
                open_run(rid, resume=True)
                st.rerun()
        with st.popover("Изменить", key="edit_" + rid):
            st.caption("Название, адрес и заметка общие для всех запусков этого обследования.")
            with st.form("meta_" + rid):
                title = st.text_input("Название", row["title"])
                address = st.text_input("Адрес", row["address"])
                note = st.text_area("Заметка", row["note"])
                if st.form_submit_button("Сохранить"):
                    history.metadata(root, row["survey_id"], title, address, note)
                    st.rerun(scope="fragment")
        with st.popover("Удалить", key="remove_" + rid):
            st.write("Удалить этот запуск, его локальные копии и правки? Исходные фото сохранятся.")
            if row["save_folder"]:
                st.caption("Файлы в выбранной папке сохранения останутся на диске.")
            if st.button("Подтвердить удаление", key="delete_" + rid, disabled=busy):
                try:
                    history.remove(root, rid)
                except (OSError, ValueError) as error:
                    st.error(str(error))
                else:
                    if st.session_state.get("open_id") == rid:
                        clear_queue()
                        st.rerun()
                    st.rerun(scope="fragment")


def render_history(root, open_run, clear_queue):
    busy = bool(st.session_state.get("job"))
    rows = history.list_runs(root)
    if not rows:
        st.info("Здесь появятся результаты после первой обработки. Снимки и правки сохраняются на этом компьютере.")
    else:
        st.html('<div class="rv-history-help">Откройте сохранённый анализ без повторной обработки '
                'или продолжите проверку с первого непроверенного снимка.</div>')
        if busy:
            st.caption("Открыть другой анализ можно после завершения или отмены обработки.")
        ids = _page(rows)
        if not ids:
            st.caption("Ничего не найдено. Измените запрос или фильтры.")
        for row in history.surveys(root, ids):
            with st.container(key="rv_run_" + row["id"]):
                _summary(row)
                _actions(root, row, busy, open_run, clear_queue)
    _legacy(root, rows, busy, open_run)
