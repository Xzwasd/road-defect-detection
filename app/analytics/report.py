"""PDF report generation for RoadVision."""

from datetime import datetime
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    Image,
    PageBreak,
)

from shared.classes import CLASSES
from shared.contracts import ROOT
from .exports import resolve_image_path
from .metrics import calculate_metrics


PAGE_WIDTH, PAGE_HEIGHT = A4

DARK = colors.HexColor("#243447")
BLUE = colors.HexColor("#426B8A")
LIGHT = colors.HexColor("#EAF0F5")
GREY = colors.HexColor("#64748B")


def _register_fonts():
    """Register Unicode fonts for Cyrillic text."""

    if "DejaVu" in pdfmetrics.getRegisteredFontNames():
        return

    project_root = Path(__file__).resolve().parents[1]

    font_path = (
        project_root
        / "assets"
        / "fonts"
        / "DejaVuSans.ttf"
    )

    if not font_path.is_file():
        raise FileNotFoundError(
            f"Шрифт не найден. Проверяемый путь: {font_path}"
        )

    pdfmetrics.registerFont(
        TTFont("DejaVu", str(font_path))
    )


def _get_styles():
    """Create PDF paragraph styles."""

    styles = getSampleStyleSheet()

    styles.add(
        ParagraphStyle(
            name="RVTitle",
            parent=styles["Title"],
            fontName="DejaVu",
            fontSize=19,
            leading=25,
            textColor=DARK,
            alignment=TA_CENTER,
            spaceAfter=12,
        )
    )

    styles.add(
        ParagraphStyle(
            name="RVHeading",
            parent=styles["Heading2"],
            fontName="DejaVu",
            fontSize=12,
            leading=16,
            textColor=DARK,
            spaceBefore=10,
            spaceAfter=7,
        )
    )

    styles.add(
        ParagraphStyle(
            name="RVBody",
            parent=styles["BodyText"],
            fontName="DejaVu",
            fontSize=9,
            leading=13,
            textColor=DARK,
        )
    )

    styles.add(
        ParagraphStyle(
            name="RVSmall",
            parent=styles["BodyText"],
            fontName="DejaVu",
            fontSize=8,
            leading=11,
            textColor=GREY,
        )
    )

    return styles


def _draw_page_number(canvas, document):
    """Draw page number and footer."""

    canvas.saveState()
    canvas.setFont("DejaVu", 8)
    canvas.setFillColor(GREY)

    canvas.drawString(
        18 * mm,
        10 * mm,
        "RoadVision — автоматическое обнаружение дефектов",
    )

    canvas.drawRightString(
        PAGE_WIDTH - 18 * mm,
        10 * mm,
        f"Страница {document.page}",
    )

    canvas.restoreState()


def _make_table(data, widths=None, header=True):
    """Create a styled table."""

    table = Table(
        data,
        colWidths=widths,
        repeatRows=1 if header else 0,
        hAlign="LEFT",
    )

    commands = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("FONTNAME", (0, 0), (-1, -1), "DejaVu"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("LEADING", (0, 0), (-1, -1), 11),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D7DEE5")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]

    if header:
        commands.extend([
            ("BACKGROUND", (0, 0), (-1, 0), DARK),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ])

        if len(data) > 1:
            commands.append(
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
                    colors.white,
                    LIGHT,
                ])
            )

    table.setStyle(TableStyle(commands))
    return table


def _make_image(path, max_width=165 * mm, max_height=90 * mm):
    image = Image(str(path))
    scale = min(max_width / image.imageWidth, max_height / image.imageHeight, 1)
    image.drawWidth = image.imageWidth * scale
    image.drawHeight = image.imageHeight * scale
    return image


def create_pdf(
    records,
    confidence_threshold=0.5,
    model_name="RoadVision",
    total_run_images=None,
    metadata=None,
    project_root=ROOT,
    run_directory=None,
):
    """Generate a PDF report and return its bytes."""

    if not records or any(
        not {"detections", "image_name", "output_path"}.issubset(record)
        for record in records
    ):
        raise ValueError("Для отчёта нужны полные результаты обработки снимков.")
    # Keep the denominator for the summary, but only load JPEGs with detections.
    photos = [(i, record) for i, record in enumerate(records, 1) if record["detections"]]
    paths = [resolve_image_path(record["output_path"], project_root, run_directory)
             for _, record in photos]
    # Explicit run directories already validate membership, including nested revisions.
    if run_directory is None and len({path.parent for path in paths}) > 1:
        raise ValueError("Для отчёта выберите фотографии одного запуска.")
    # Inference has already applied the threshold. Count exactly the boxes on the JPEG.
    metrics = calculate_metrics(records, confidence_threshold)
    _register_fonts()

    metadata = metadata or {}
    buffer = BytesIO()
    styles = _get_styles()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=20 * mm,
        title="Отчёт RoadVision",
        author="RoadVision",
    )

    story = []

    title = metadata.get(
        "title",
        "Отчёт об обнаружении дефектов дорожного покрытия",
    )

    story.append(Paragraph(escape(title), styles["RVTitle"]))
    story.append(Paragraph("RoadVision", styles["RVHeading"]))
    story.append(Spacer(1, 5))

    report_date = datetime.now().strftime("%d.%m.%Y %H:%M")

    details = [
        ["Параметр", "Значение"],
        ["Дата формирования", report_date],
        ["Модель", Paragraph(escape(str(model_name)), styles["RVBody"])],
        ["Порог уверенности", f"{confidence_threshold:.0%}" if confidence_threshold is not None else "Неизвестен"],
        ["Город", str(metadata.get("city") or "Не указан")],
        ["Участок", str(metadata.get("location") or "Не указан")],
        ["Исполнитель", str(metadata.get("author") or "Не указан")],
        ["Дата обследования", str(metadata.get("date") or "Не указана")],
    ]

    for row in details[4:]:
        row[1] = Paragraph(escape(row[1]), styles["RVBody"])

    story.append(
        _make_table(
            details,
            widths=[55 * mm, 115 * mm],
        )
    )

    total_images = metrics["total_images"]
    total_detections = metrics["total_detections"]
    images_with_detections = metrics["images_with_detections"]
    class_counts = metrics["class_counts"]

    story.append(Paragraph("Общая статистика", styles["RVHeading"]))

    summary = [
        ["Показатель", "Значение"],
        ["Количество фотографий", str(total_images)],
        ["Фотографии с обнаружениями", str(images_with_detections)],
        [
            "Фотографии без обнаружений",
            str(total_images - images_with_detections),
        ],
        ["Всего обнаруженных объектов", str(total_detections)],
        [
            "Доля фотографий с обнаружениями",
            (
                f"{images_with_detections / total_images:.1%}"
                if total_images else "0%"
            ),
        ],
    ]

    story.append(
        _make_table(
            summary,
            widths=[110 * mm, 60 * mm],
        )
    )

    if total_run_images is not None:
        story.append(Spacer(1, 5))
        story.append(
            Paragraph(
                f"В статистике учтено {total_images} из {total_run_images} фотографий. "
                f"Фото с обнаружениями в отчёте — {images_with_detections}.",
                styles["RVSmall"],
            )
        )

    story.append(Paragraph(
        "Распределение дефектов по классам",
        styles["RVHeading"],
    ))

    class_data = [["Класс дефекта", "Количество объектов"]]

    for class_id, count in sorted(
        class_counts.items(),
        key=lambda item: item[1],
        reverse=True,
    ):
        if not count:
            continue
        class_data.append([
            CLASSES[class_id].label,
            str(count),
        ])

    if len(class_data) == 1:
        class_data.append(["Обнаружений нет", "0"])

    story.append(
        _make_table(
            class_data,
            widths=[110 * mm, 60 * mm],
        )
    )

    if metadata.get("comment"):
        story.append(Paragraph("Комментарий", styles["RVHeading"]))
        story.append(
            Paragraph(escape(str(metadata["comment"])), styles["RVBody"])
        )

    if not photos:
        story.append(Paragraph(
            "В выбранной версии результатов нет обнаружений. "
            "Фотографии в отчёт не включены.", styles["RVBody"],
        ))

    for (index, record), path in zip(photos, paths, strict=True):
        story.append(PageBreak())
        detections = record["detections"]
        image_name = escape(record["image_name"])
        section = [
            Paragraph(f"Фотография {index} · {image_name}", styles["RVHeading"]),
            Spacer(1, 5),
            _make_image(path),
            Spacer(1, 8),
        ]
        section.append(
            Paragraph("Обнаруженные объекты", styles["RVHeading"])
        )

        detection_data = [[
            "№",
            "Класс дефекта",
            "Уверенность",
            "Рамка (x1, y1, x2, y2), px",
        ]]

        for detection_index, detection in enumerate(
            detections,
            start=1,
        ):
            detection_data.append([
                str(detection_index),
                CLASSES[detection["class_id"]].label,
                f"{detection['confidence']:.1%}" if detection["confidence"] is not None else "—",
                ", ".join(f"{coord:.1f}" for coord in detection["bbox"]),
            ])

        section.append(
            _make_table(
                detection_data,
                widths=[12 * mm, 52 * mm, 30 * mm, 76 * mm],
            )
        )

        story.extend(section)

    story.append(Spacer(1, 12))
    story.append(
        Paragraph(
            ("В отчёте учтены сохранённые правки. Прочерк означает отсутствие оценки модели."
             if any("revision" in r for r in records)
             else "Результаты получены автоматически и требуют визуальной проверки специалистом."),
            styles["RVSmall"],
        )
    )

    document.build(
        story,
        onFirstPage=_draw_page_number,
        onLaterPages=_draw_page_number,
    )

    buffer.seek(0)
    return buffer.getvalue()
