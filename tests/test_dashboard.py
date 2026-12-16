from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from shared.contracts import ROOT
from app import history
from app.pipeline import process
from app.uploader import Collection, Entry
from test_inputs import photo

class Detector:
    def __init__(self):
        self.n=0
    def predict(self,*args):
        self.n+=1
        return [dict(class_id=4,confidence=.9,bbox=[2,2,20,20])] if self.n==1 else []

class DashboardTests(TestCase):
    def test_history_reopens_and_dashboard_gets_successful_images(self):
        with TemporaryDirectory() as work:
            root=Path(work)
            data=Collection('Проверка', [Entry('a.png',photo()),Entry('b.png',photo()),Entry('bad.png',b'invalid')])
            run=process(data,Detector(),.25,lambda *_: None,root)
            self.addCleanup(run.previews.cleanup)
            rid=run.image_ids[0].split('-')[0]
            app=AppTest.from_file(str(ROOT/'app'/'streamlit_app.py'))
            with patch('shared.contracts.ROOT',root), patch('streamlit.html'), \
                 patch('app.analytics.render_dashboard') as dashboard, patch('app.gallery.show_gallery'), \
                 patch('app.review.render_editor'), patch.object(Path,'read_text',self.read_assets):
                history.metadata(root, history.current(root, rid)["survey_id"], "Улица", "", "Участок 42")
                app.session_state["rv_settings_tabs"] = "История"
                app.session_state["history_query"] = "УЧАСТОК 42"

                def open_settings(component, show_history):
                    from app.settings import read_settings, settings_dialog
                    import streamlit as st
                    st.session_state.preferences = read_settings(root / "prefs.json")
                    if not st.session_state.get("open_id"):
                        settings_dialog(show_history)

                with patch("app.settings.show_header", open_settings):
                    app.run(timeout=15)
                    self.assertFalse(app.exception)
                    app.button(key='open_'+rid).click().run(timeout=15)
                self.assertFalse(app.exception)
                self.assertEqual([item.name for item in app.session_state["source"].items],
                                 ["a.png", "b.png"])
                self.assertEqual(app.session_state["survey_id"],
                                 history.current(root, rid)["survey_id"])
                dashboard.assert_called_once_with(run.results)
                self.assertEqual(dashboard.call_args.args[0][1]['detections'],[])

    @staticmethod
    def read_assets(path, encoding=None, errors=None):
        target=ROOT/'app'/'assets'/path.name if path.parent.name=='assets' else path
        with target.open(encoding=encoding,errors=errors) as f:
            return f.read()
