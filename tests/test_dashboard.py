import json
from unittest import TestCase
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from shared.contracts import ROOT
from app.pipeline import Run
from app.uploader import Collection, Entry


class DashboardTests(TestCase):
    def test_dashboard_receives_full_results(self):
        results = json.loads((ROOT / "docs" / "results.json").read_text("utf-8"))
        app = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"))
        app.session_state["generation"] = 1
        app.session_state["source"] = Collection("test", [Entry("photo.jpg", b"")])
        app.session_state["run"] = Run(.25, None, results=results)
        app.session_state["notice"] = ""
        with patch("app.analytics.render_dashboard") as dashboard, patch("app.gallery.show_gallery"):
            app.run(timeout=15)
            self.assertFalse(app.exception)
            dashboard.assert_called_once_with(results)
            self.assertEqual(dashboard.call_args.args[0][1]["detections"], [])
