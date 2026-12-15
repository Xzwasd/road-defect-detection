
"""PDF report generation for RoadVision."""

from datetime import datetime
from io import BytesIO
from pathlib import Path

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
    KeepTogether,
)

from shared.classes import CLASSES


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


def _safe_number(value, default=0.0):
    """Convert a value to float safely."""

    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _get_class_name(class_id):
    """Get Russian class label."""

    try:
        return CLASSES[int(class_id)].label
    except (KeyError, IndexError, TypeError, ValueError):
        return f"Класс {class_id}"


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


def _filter_detections(detections, confidence_threshold):
    """Filter detections by confidence threshold."""

    return [
        detection
        for detection in (detections or [])
        if _safe_number(detection.get("confidence")) >= confidence_threshold
    ]


def _make_image(path, max_width=165 * mm, max_height=90 * mm):
    """Create an image preserving its aspect ratio."""

    path = Path(path)

    if not path.is_file():
        return None

    try:
        image = Image(str(path))
        scale = min(
            max_width / image.imageWidth,
            max_height / image.imageHeight,
            1,
        )
        image.drawWidth = image.imageWidth * scale
        image.drawHeight = image.imageHeight * scale
        return image
    except Exception:
        return None


def create_pdf(
    records,
    confidence_threshold=0.5,
    model_name="RoadVision",
    total_run_images=None,
    metadata=None,
):
    """Generate a PDF report and return its bytes."""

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

    story.append(Paragraph(title, styles["RVTitle"]))
    story.append(Paragraph("RoadVision", styles["RVHeading"]))
    story.append(Spacer(1, 5))

    report_date = datetime.now().strftime("%d.%m.%Y %H:%M")

    details = [
        ["Параметр", "Значение"],
        ["Дата формирования", report_date],
        ["Модель", str(model_name)],
        ["Порог уверенности", f"{confidence_threshold:.0%}"],
        ["Город", str(metadata.get("city") or "Не указан")],
        ["Участок", str(metadata.get("location") or "Не указан")],
        ["Исполнитель", str(metadata.get("author") or "Не указан")],
        ["Дата обследования", str(metadata.get("date") or "Не указана")],
    ]

    story.append(
        _make_table(
            details,
            widths=[55 * mm, 115 * mm],
        )
    )

    total_images = len(records)
    total_detections = 0
    images_with_detections = 0
    class_counts = {}

    filtered_records = []

    for record in records:
        detections = _filter_detections(
            record.get("detections"),
            confidence_threshold,
        )

        filtered_records.append((record, detections))

        if detections:
            images_with_detections += 1

        total_detections += len(detections)

        for detection in detections:
            class_id = detection.get("class_id", -1)
            class_counts[class_id] = (
                class_counts.get(class_id, 0) + 1
            )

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
                f"В отчёт включено {total_images} из "
                f"{total_run_images} фотографий.",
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
        class_data.append([
            _get_class_name(class_id),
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
            Paragraph(str(metadata["comment"]), styles["RVBody"])
        )

    for index, (record, detections) in enumerate(
        filtered_records,
        start=1,
    ):
        story.append(PageBreak())

        image_name = str(
            record.get("image_name") or f"Фотография {index}"
        )

        section = [
            Paragraph(
                f"Фотография {index}: {image_name}",
                styles["RVHeading"],
            )
        ]

        image = _make_image(record.get("output_path", ""))

        if image is not None:
            section.extend([
                Spacer(1, 5),
                image,
                Spacer(1, 8),
            ])
        else:
            section.append(
                Paragraph(
                    "Обработанное изображение недоступно.",
                    styles["RVSmall"],
                )
            )

        section.append(
            Paragraph("Обнаруженные объекты", styles["RVHeading"])
        )

        if not detections:
            section.append(
                Paragraph(
                    "При выбранном пороге модель не обнаружила дефектов.",
                    styles["RVBody"],
                )
            )
        else:
            detection_data = [[
                "№",
                "Класс дефекта",
                "Уверенность",
            ]]

            for detection_index, detection in enumerate(
                detections,
                start=1,
            ):
                class_id = detection.get("class_id", -1)
                confidence = _safe_number(
                    detection.get("confidence")
                )

                detection_data.append([
                    str(detection_index),
                    _get_class_name(class_id),
                    f"{confidence:.1%}",
                ])

            section.append(
                _make_table(
                    detection_data,
                    widths=[15 * mm, 100 * mm, 55 * mm],
                )
            )

        # Keep sections together only when they fit naturally.
        story.extend(section)

    story.append(Spacer(1, 12))
    story.append(
        Paragraph(
            "Результаты получены автоматически и требуют "
            "визуальной проверки специалистом.",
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