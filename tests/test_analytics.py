"""Regression checks for analytics, selection and the actual download panel."""

import csv
from copy import deepcopy
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image
from streamlit.testing.v1 import AppTest

from app.analytics import _ordered_details, report
from app.analytics.charts import plot_confidence_distribution, plot_detections_by_class, plot_top_images
from app.analytics.exports import create_zip
from app.analytics.metrics import calculate_metrics
from app.analytics.panel import summary_csv
from app.analytics.report import create_pdf
from shared.classes import CLASSES
from shared.contracts import ROOT


def sample(folder):
    def photo(number, name, *boxes):
        return dict(image_name=name, output_path=f"outputs/{folder}/{number:06}.jpg",
                    detections=[dict(class_id=k, class_name=CLASSES[k].name,
                                     confidence=score, bbox=[1, 2, 20, 30])
                                for k, score in boxes])
    return [
        photo(1, "двор.jpg", (4, .91), (4, .80), (0, .62)),
        photo(2, "парк[1].jpg"),
        photo(3, "двор.jpg", (1, .40)),
    ]


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        (ROOT / "outputs").mkdir(exist_ok=True)
        folder = TemporaryDirectory(dir=ROOT / "outputs")
        self.addCleanup(folder.cleanup)
        self.records = sample(Path(folder.name).name)
        for record in self.records:
            Image.new("RGB", (72, 50), "gray").save(ROOT / record["output_path"])

    def dashboard(self, records=None):
        app = AppTest.from_string("""
import streamlit as st
from app.analytics import render_dashboard
from app.pipeline import Run
st.session_state.run = Run(.25, None, results=st.session_state.records)
render_dashboard(st.session_state.records)
""", default_timeout=20)
        app.session_state["records"] = records or self.records
        app.run()
        self.assertFalse(app.exception)
        return app

    def click(self, app, label):
        next(b for b in app.button if b.label == label).click().run()
        self.assertFalse(app.exception)

    def test_defect_palette_matches_frames_and_charts(self):
        palette = ["#56AEF5", "#4368F6", "#8A6DF8", "#8E8E93", "#E27EC9"]
        self.assertEqual([CLASSES[k].color for k in range(5)], palette)
        palette[3] = "#ADB5C6"  # preserve the lighter grey in the charts
        expected = {CLASSES[i].label: color for i, color in enumerate(palette)}
        metrics = calculate_metrics(self.records)
        for chart in (plot_detections_by_class(metrics["class_statistics"]),
                      plot_top_images(metrics["top_images"])):
            self.assertEqual({bar.name: bar.marker.color for bar in chart.data}, expected)

    def test_metrics_and_distinct_top_bars(self):
        original = deepcopy(self.records)
        metrics = calculate_metrics(self.records, .25)
        self.assertEqual(metrics["total_detections"], 4)
        self.assertEqual(metrics["images_with_detections"], 2)
        self.assertEqual(metrics["class_statistics"]["Ямы"]["images_count"], 1)
        self.assertEqual(metrics["review_images"][0]["image_number"], 3)
        fig = plot_top_images(metrics["top_images"])
        self.assertEqual([a.y for a in fig.layout.annotations], ["№1", "№3"])
        self.assertEqual(list(fig.data[0].y), [a.y for a in fig.layout.annotations])
        self.assertEqual([a.text for a in fig.layout.annotations], ["3", "1"])
        filtered = calculate_metrics(self.records, selected_class_ids=[1])
        self.assertEqual(filtered["image_details"][0]["№"], 3)
        self.assertEqual(self.records, original)

    def test_confidence_line_preserves_bins(self):
        distribution = calculate_metrics(self.records)["confidence_distribution"]
        line = plot_confidence_distribution(distribution).data[0]
        self.assertEqual(line.type, "scatter")
        self.assertIn("lines", line.mode)
        self.assertEqual(list(line.x), list(range(5, 100, 10)))
        self.assertEqual(list(line.y), distribution["counts"])
        self.assertEqual([row[0] for row in line.customdata], distribution["intervals"])

    def test_literal_search_and_numeric_sort(self):
        details = calculate_metrics(self.records)["image_details"]
        for query in ("[", "ПАРК[1]."):
            self.assertEqual(_ordered_details(details, query, "№", False)["№"].tolist(), [2])
        for descending, order in [(True, [1, 3, 2]), (False, [3, 1, 2])]:
            frame = _ordered_details(details, "", "Средняя уверенность", descending)
            self.assertEqual(frame["№"].tolist(), order)

    def test_downloads_and_review(self):
        app = self.dashboard()
        self.assertTrue(any("40.0%" in row.value and "№3" in row.value for row in app.text))
        app.multiselect[0].select("Ямы").run()
        self.assertFalse(app.exception)
        self.assertEqual(app.selectbox[0].value, "С обнаружениями")
        self.assertEqual([m.value for m in app.metric][::3], ["1", "3"])
        app.checkbox(key="analytics_include_pdf").check().run()
        with patch("app.analytics.panel.create_pdf", wraps=create_pdf) as pdf, \
                patch.object(report, "_make_table", wraps=report._make_table) as tables:
            self.click(app, "Создать ZIP")
            self.click(app, "Сформировать")
            summary = dict(tables.call_args_list[1].args[0])
            self.assertEqual(summary["Всего обнаруженных объектов"], "3")
            self.assertEqual(summary["Фотографии с обнаружениями"], "1")
            self.assertEqual(tables.call_args_list[-1].args[0][1][1:3], ["Ямы", "91.0%"])
            self.assertEqual(pdf.call_args.args[0], self.records[:1])
            self.assertEqual(pdf.call_args.kwargs["total_run_images"], 3)
            self.assertEqual(pdf.call_args.kwargs["confidence_threshold"], .25)
        with ZipFile(BytesIO(app.session_state["analytics_zip"])) as archive:
            self.assertEqual(archive.read("report.pdf"), app.session_state["analytics_pdf"])
            self.assertTrue(archive.read("report.pdf").startswith(b"%PDF-"))
            self.assertEqual(len(json.loads(archive.read("results.json"))), 1)
        app.selectbox[0].select("Без обнаружений").run()
        self.assertFalse(app.exception)
        self.assertEqual(app.multiselect[0].value, [])
        self.assertNotIn("analytics_zip", app.session_state)
        self.assertNotIn("analytics_pdf", app.session_state)
        self.click(app, "Подготовить PDF-отчёт")
        self.click(app, "Сформировать")
        app.session_state["records"] = sample("another-run")
        app.run()
        self.assertFalse(app.exception)
        self.assertNotIn("analytics_pdf", app.session_state)
        self.assertEqual(app.selectbox[0].value, "Все снимки")

    def test_report_form_and_cancel(self):
        from datetime import date

        app = self.dashboard()
        self.click(app, "Подготовить PDF-отчёт")
        self.click(app, "Отмена")
        self.assertNotIn("analytics_pdf", app.session_state)
        self.click(app, "Подготовить PDF-отчёт")
        app.text_input[0].input(" Тестовый город ")
        app.text_input[1].input("Участок 4 & 5")
        app.text_input[2].input("Исполнитель")
        app.date_input[0].set_value(date(2026, 12, 15))
        with patch("app.analytics.panel.create_pdf", wraps=create_pdf) as pdf:
            self.click(app, "Сформировать")
            self.assertEqual(pdf.call_args.kwargs["metadata"], dict(
                city="Тестовый город", location="Участок 4 & 5", author="Исполнитель", date="15.12.2026",
            ))

    def test_selection_paging_and_reset(self):
        records = self.records + [
            dict(self.records[1], output_path=f"outputs/test/{n}.jpg") for n in range(23)
        ]
        app = self.dashboard(records)
        self.click(app, "Открыть детализацию")
        self.click(app, "Выбрать все на странице")
        self.assertEqual(len(app.session_state["analytics_selected"]), 25)
        app.number_input[0].set_value(2).run()
        self.assertFalse(app.exception)
        app.checkbox[0].check().run()
        self.assertEqual(len(app.session_state["analytics_selected"]), 26)
        app.text_input[0].input("[").run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.session_state["analytics_selected"]), 26)
        self.click(app, "Снять все отметки")
        self.assertFalse(any(c.value for c in app.checkbox))
        app.checkbox[0].check().run()
        self.click(app, "Сбросить")
        self.assertFalse(app.session_state["analytics_selected"])
        self.assertFalse(any(c.value for c in app.checkbox))

    def test_focus_opens_correct_page_after_sort(self):
        records = [dict(self.records[1], output_path=f"outputs/test/{n}.jpg") for n in range(26)]
        records += self.records
        app = self.dashboard(records)
        app.session_state["analytics_focus"] = self.records[2]["output_path"]
        self.click(app, "Открыть детализацию")
        self.assertEqual(app.number_input[0].value, 2)
        self.assertTrue(any("№29" in row.value for row in app.text))
        app.selectbox(key="analytics_sort_direction").select("По убыванию").run()
        app.session_state["analytics_focus"] = self.records[2]["output_path"]
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(app.number_input[0].value, 1)
        self.assertIn("№29", app.checkbox[0].label)

    def test_selected_mode_and_invalidated_pdf(self):
        app = self.dashboard()
        self.assertIn("Экспорт", [section.label for section in app.expander])
        self.click(app, "Открыть детализацию")
        app.checkbox[2].check().run()
        app.selectbox(key="analytics_mode").select("Отмеченные снимки").run()
        with patch("app.analytics.panel.create_pdf", wraps=create_pdf) as pdf:
            self.click(app, "Подготовить PDF-отчёт")
            self.click(app, "Сформировать")
            self.assertEqual(pdf.call_args.args[0], self.records[2:])
        app.checkbox[0].check().run()
        self.assertNotIn("analytics_pdf", app.session_state)
        app.selectbox[0].select("Без обнаружений").run()
        self.assertFalse(app.session_state["analytics_selected"])
        self.assertFalse(app.get("download_button"))
        app.selectbox(key="analytics_mode").select("Все обработанные фотографии").run()
        self.click(app, "Создать ZIP")
        with ZipFile(BytesIO(app.session_state["analytics_zip"])) as archive:
            self.assertEqual(len(json.loads(archive.read("results.json"))), 3)

    def test_archive_and_csv_formats(self):
        self.records[0]["image_name"] = " =пример.jpg"
        original = deepcopy(self.records)
        with TemporaryDirectory() as tmp:
            with ZipFile(create_zip(self.records, destination=tmp)) as archive:
                self.assertIsNone(archive.testzip())
                rows = json.loads(archive.read("results.json"))
                self.assertEqual(rows[0]["image_name"], self.records[0]["image_name"])
                for row, record in zip(rows, self.records, strict=True):
                    self.assertEqual(archive.read(row["output_path"]),
                                     (ROOT / record["output_path"]).read_bytes())
                data = archive.read("detections.csv").decode("utf-8-sig")
                reader = csv.DictReader(StringIO(data), delimiter=";")
                self.assertEqual(reader.fieldnames[0], "image_name")
                detections = list(reader)
                self.assertEqual(len(detections), 5)
                self.assertEqual(detections[0]["image_name"], "' =пример.jpg")
        text = summary_csv(calculate_metrics(self.records)["image_details"]).decode("utf-8-sig")
        self.assertEqual(next(csv.DictReader(StringIO(text), delimiter=";"))["Имя фото"],
                         "' =пример.jpg")
        self.assertEqual(original, self.records)

    def test_pdf_only_embeds_positive_photos_but_counts_all(self):
        with patch.object(report, "_make_image", wraps=report._make_image) as embed, \
                patch.object(report, "_make_table", wraps=report._make_table) as tables:
            pdf = create_pdf(self.records, confidence_threshold=.25, total_run_images=3)
            self.assertEqual([call.args[0].name for call in embed.call_args_list],
                             ["000001.jpg", "000003.jpg"])
            summary = dict(tables.call_args_list[1].args[0])
            self.assertEqual(summary["Количество фотографий"], "3")
            self.assertEqual(summary["Фотографии без обнаружений"], "1")
            self.assertEqual(summary["Всего обнаруженных объектов"], "4")
        with TemporaryDirectory() as temp:
            path = create_zip(self.records, destination=temp, include_pdf=True, pdf_bytes=pdf)
            with ZipFile(path) as archive:
                self.assertEqual(archive.read("report.pdf"), pdf)
                self.assertIn("images/000002.jpg", archive.namelist())
                self.assertEqual(len(json.loads(archive.read("results.json"))), 3)

    def test_summary_only_without_detections(self):
        with patch.object(report, "_make_image") as embed, patch.object(
                report, "PageBreak", wraps=report.PageBreak) as page_break:
            pdf = create_pdf(self.records[1:2])
            self.assertTrue(pdf.startswith(b"%PDF-"))
            embed.assert_not_called()
            page_break.assert_not_called()

    def test_invalid_export(self):
        with self.assertRaises(ValueError):
            create_pdf(calculate_metrics(self.records)["image_details"])
        for export in (create_zip, create_pdf):
            with self.assertRaises(FileNotFoundError):
                export(sample("missing-test-run"))
            with self.assertRaises(ValueError):
                export([dict(self.records[0], output_path="README.md")])
