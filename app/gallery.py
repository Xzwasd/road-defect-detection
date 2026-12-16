from dataclasses import asdict
from pathlib import Path

import streamlit as st

from app.pipeline import Run
from shared.classes import CLASSES
from shared.contracts import ROOT


@st.cache_resource
def gallery_component():
    assets = ROOT / "app" / "assets"
    return st.components.v2.component(
        "roadvision_gallery", isolate_styles=False,
        js=(assets / "gallery.js").read_text("utf-8"),
        css=(assets / "gallery.css").read_text("utf-8"),
        html=(assets / "gallery.html").read_text("utf-8"),
    )


def show_gallery(run: Run):
    data = {
        "base": run.url,
        "palette": {str(key): asdict(CLASSES[key]) for key in [4, 2, 0, 1, 3]},
        "photos": [
            {
                "id": run.image_ids[i] if i < len(run.image_ids) else None,
                "name": result["image_name"],
                "file": run.preview_files[i] if run.preview_files else Path(result["output_path"]).name,
                "boxes": result["detections"],
                "size": size,
            }
            for i, (result, size) in enumerate(zip(run.results, run.sizes, strict=True))
        ],
    }
    event=gallery_component()(key="gallery-" + run.revision, data=data,on_review_change=lambda: None)
    return event.review
