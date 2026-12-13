"""Dashboard extension point. See docs/dashboard.md for the agreed data format."""
import streamlit as st

from shared.contracts import ImageResult


def render_dashboard(results: list[ImageResult]) -> None:
    """Replace this placeholder with the dashboard built by the analytics team."""
    st.html('<div class="rv-label">Аналитика</div>'
            '<div class="rv-hint">Здесь появится аналитический дашборд после подключения модуля.</div>')
