"""Short-lived, non-blocking status panel for long local operations."""

from contextlib import contextmanager

import streamlit as st

from shared.contracts import ROOT


@st.cache_resource
def _inspector():
    return st.components.v2.component(
        "roadvision_activity", isolate_styles=False,
        html=(ROOT / "app/assets/inspector.html").read_text(encoding="utf-8"),
        js="""export default function ({parentElement, data}) {
          parentElement.querySelector(".rv-working span").textContent = data;
        }""",
    )


def show_activity(message):
    _inspector()(data=message, key=f"activity_{message}")


@contextmanager
def working(message: str):
    slot = st.empty()
    try:
        with slot.container():
            show_activity(message)
        yield
    finally:
        slot.empty()
