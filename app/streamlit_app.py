"""RoadVision entry point: python -m streamlit run app/streamlit_app.py."""
from html import escape
from datetime import datetime
import json
from pathlib import Path
import sys

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.analytics import render_dashboard
from app.gallery import show_gallery
from app import history
from app.pipeline import cancel, launch, manifest, previews
from app.uploader import choose_folder, from_upload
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
    state.open_id = None
    state.survey_id = None
    state.pop("view_key",None)


def upload():
    file = state.get(f"file_{state.generation}")
    select(None)
    if file:
        try:
            select(from_upload(file.name, file.getvalue()))
        except ValueError as error:
            state.notice = str(error)


def pick_folder():
    try:
        folder = choose_folder()
        if folder:
            state.generation += 1
            select(folder)
    except (ValueError, RuntimeError, OSError) as error:
        state.notice = str(error)


@st.cache_resource
def initialize():
    history.init(ROOT)
    history.recover(ROOT)
    for row in history.surveys(ROOT):
        if row["status"] == "interrupted" and not (ROOT/"outputs"/row["id"]/"results.json").exists():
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
    state.open_id, state.survey_id = job[:2]
    state.job = None
    state.pop("view_key",None)
    st.rerun()


def history_panel():
    with st.expander("История"):
        col1,col2,col3 = st.columns(3)
        query=col1.text_input("Название или улица",key="history_query").casefold().strip()
        period=col2.date_input("Период",value=(),key="history_dates")
        status=col3.selectbox("Статус",["Все",*history.STATUSES.values()],key="history_status")
        rows=history.surveys(ROOT)
        known={row["id"] for row in rows}|{Path(row["imported_from"]).parent.name for row in rows if row["imported_from"]}
        old=[p for p in (ROOT/"outputs").glob("*/results.json") if p.parent.name not in known]
        if old:
            legacy=st.selectbox("Старые результаты (только просмотр)",old,format_func=lambda p:p.parent.name)
            if st.button("Импортировать"):
                try:
                    state.open_id=history.import_legacy(ROOT,legacy)
                    state.pop("view_key",None)
                    st.rerun()
                except (ValueError,OSError,KeyError,TypeError) as error:
                    st.error(f"Не удалось импортировать: {error}")
        shown=0
        for row in rows:
            stamp=datetime.fromisoformat(row["started"]).astimezone()
            if query not in (row["title"]+" "+row["address"]).casefold():
                continue
            if len(period)==2 and not period[0]<=stamp.date()<=period[1]:
                continue
            status_text=history.STATUSES[row["status"]]
            if status!="Все" and status!=status_text:
                continue
            shown+=1
            confidence=f'{row["confidence"]:.0%}' if row["confidence"] is not None else "неизвестен"
            checked="Проверено" if row["saved"] and row["checked"]==row["saved"] else ("Проверяется" if row["reviewed"] else "Не проверено")
            st.text(f'{stamp:%d.%m.%Y %H:%M} · {row["title"]} · {row["address"] or "Адрес не указан"}')
            st.caption(f'{status_text} · {row["saved"]+row["skipped"]}/{row["total"]} обработано · ошибок {row["skipped"]} · порог {confidence} · {checked}')
            if row["status"] in history.ACTIVE:
                continue
            left,middle,right=st.columns(3)
            rid=row["id"]
            if left.button("Открыть",key="open_"+rid):
                state.open_id=rid
                state.pop("view_key",None)
                st.rerun()
            with middle.popover("Название / адрес / заметка"):
                with st.form("meta_"+rid):
                    title=st.text_input("Название",row["title"])
                    address=st.text_input("Адрес",row["address"])
                    note=st.text_area("Заметка",row["note"])
                    if st.form_submit_button("Сохранить"):
                        history.metadata(ROOT,row["survey_id"],title,address,note)
                        st.rerun()
            with right.popover("Удалить"):
                st.write("Будут удалены запись запуска, локальные копии снимков, результаты и правки этого запуска. Исходные пользовательские файлы не затрагиваются.")
                if st.button("Подтвердить удаление", key="delete_"+rid):
                    try:
                        history.remove(ROOT,rid)
                        if state.get("open_id")==rid:
                            state.open_id=None
                            state.run=None
                        if state.survey_id==row["survey_id"]:
                            state.survey_id=None
                        st.rerun()
                    except (OSError,ValueError) as error:
                        st.error(str(error))
        if not shown:
            st.caption("Обследований по этим условиям нет.")


def result_panel(rid):
    from app.review import render_editor, review_number, revision_status
    row = history.current(ROOT,rid)
    if row is None:
        return
    status=history.STATUSES[row["status"]]
    remainder=row["total"]-row["saved"]-row["skipped"]
    st.info(f'{status}. Сохранено {row["saved"]} из {row["total"]}; пропущено {row["skipped"]}; не обработано {remainder}.')
    if row["error"]:
        st.error(row["error"])
    reviewed=st.radio("Версия результата",("Предсказания YOLO","С учётом правок"),horizontal=True,key="mode_"+rid)=="С учётом правок"
    key=(rid,reviewed,tuple(review_number(ROOT,im["id"]) for im,_ in history.images(ROOT,rid) if im["status"]=="ok") if reviewed else ())
    if state.get("view_key")!=key:
        state.run=previews(ROOT,row,reviewed)
        state.view_key=key
    run=state.run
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
    entries=dict((im["id"], (im["ordinal"], im["name"])) for im,_ in history.images(ROOT,rid) if im["status"]=="ok")
    checked=sum(revision_status(ROOT, image_id)=="Проверено" for image_id in run.image_ids)
    st.caption(f"Проверено снимков: {checked} из {len(run.image_ids)}")
    with st.expander("Проверить рамки", expanded=state.get("editor_open_"+rid,False)):
        selected=st.selectbox("Снимок",run.image_ids,format_func=lambda id: f"{entries[id][0]}. {entries[id][1]}",key="photo_"+rid)
        before=review_number(ROOT,selected)
        render_editor(ROOT,selected)
        after=review_number(ROOT,selected)
        version_key="version_"+selected
        if after!=before or state.get(version_key,after)!=after:
            state[version_key]=after
            state.pop("view_key",None)
            st.rerun()
        state[version_key]=after
    with st.container(key="resultsbox"):
        render_dashboard(run.results)
    if reviewed:
        records=[dict({k:v for k,v in res.items() if k!="preview_file"},image_id=id,revision=number)
                 for id,res,number in zip(run.image_ids,run.results,run.revision_numbers,strict=True)]
        st.download_button("Скачать проверяемый JSON",json.dumps({"schema_version":2,"images":records},ensure_ascii=False,indent=2),
                           file_name="results-v2.json",mime="application/json")
    else:
        st.download_button("Скачать исходный JSON",json.dumps(run.results,ensure_ascii=False,indent=2),
                           file_name="results.json",mime="application/json")


def main():
    st.set_page_config(page_title="RoadVision", layout="wide")
    if "open_id" not in state:
        state.generation = 0
        select(None)
    initialize()
    st.html(ASSETS / "styles.css")
    header()(key="brand")
    history_panel()
    if not state.open_id:
        hero()(key="intro")
    try:
        cfg=configuration()
        default=round(100*cfg["confidence"])
    except (ValueError, KeyError) as error:
        st.error(f"Ошибка конфигурации модели. {error}")
        return
    busy=bool(state.get("job"))
    with st.container(key="imports"):
        st.html('<div class="rv-label">Загрузка фотографий</div>')
        left,right=st.columns([3.5,1])
        left.file_uploader("Фотография или ZIP",type=["jpg","jpeg","png","zip"],key=f"file_{state.generation}",
                           label_visibility="collapsed",on_change=upload,max_upload_size=512,disabled=busy)
        right.button("Выбрать папку",key="folder",on_click=pick_folder,width="stretch",disabled=busy)
        if state.notice:
            st.warning(state.notice)
        if state.source:
            st.html(f'<div class="rv-hint">{escape(state.source.label)} · Фотографий в очереди: {len(state.source.items)}</div>')
        st.caption("Успешные снимки и чистые копии хранятся локально для повторного просмотра и правок.")
        controls,start=st.columns([3.5,1],vertical_alignment="center")
        threshold=controls.slider("Порог уверенности",1,100,default,format="%d%%",key="threshold",disabled=busy)/100
        label="Обработать повторно" if state.survey_id else "Обработать"
        if start.button(label,type="primary",width="stretch",disabled=busy or not state.source):
            state.job=launch(state.source,get_detector,threshold,cfg,survey_id=state.survey_id)
            st.rerun()
    if busy:
        progress()
    if state.open_id:
        result_panel(state.open_id)


if __name__ == "__main__":
    main()
