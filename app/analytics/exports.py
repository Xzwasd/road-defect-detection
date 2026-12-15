
"""ZIP export utilities for RoadVision."""

import csv
import copy
import io
import json
import shutil
import zipfile

from datetime import datetime
from pathlib import Path, PurePosixPath

from shared.classes import CLASSES


PROJECT_ROOT = Path(__file__).resolve().parents[2]

CSV_COLUMNS = [
    "image_name",
    "output_path",
    "class_id",
    "class_name",
    "class_label_ru",
    "confidence",
    "x1",
    "y1",
    "x2",
    "y2",
]


def build_export_records(
    all_results,
    current_results,
    selected_paths,
    export_mode,
):
    """Build one ordered list of records for export."""

    if export_mode == "Текущая выборка":
        source = current_results

    elif export_mode == "Все обработанные фотографии":
        source = all_results

    elif export_mode == "Отмеченные снимки":
        selected_paths = set(selected_paths)

        source = [
            result
            for result in all_results
            if result["output_path"] in selected_paths
        ]

    else:
        raise ValueError("Неизвестный режим экспорта.")

    return list(source)


def _resolve_image_path(output_path, project_root):
    """Resolve and validate an image path."""

    root = Path(project_root).resolve()
    image_path = (root / output_path).resolve()

    try:
        relative_path = image_path.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            f"Путь выходит за пределы проекта: {output_path}"
        ) from exc

    if not relative_path.parts or relative_path.parts[0] != "outputs":
        raise ValueError(
            f"Файл не относится к каталогу результатов: {output_path}"
        )

    if not image_path.is_file():
        raise FileNotFoundError(
            f"Не найден обработанный JPEG: {output_path}"
        )

    if image_path.suffix.lower() not in {".jpg", ".jpeg"}:
        raise ValueError(
            f"Ожидался обработанный JPEG: {output_path}"
        )

    return image_path


def _get_archive_names(records):
    """Create unique image names inside the archive."""

    names = []
    used_names = set()

    for result in records:
        original_path = PurePosixPath(
            str(result["output_path"]).replace("\\", "/")
        )

        filename = original_path.name

        if filename in used_names:
            raise ValueError(
                f"Повторяется имя обработанного файла: {filename}"
            )

        used_names.add(filename)
        names.append(f"images/{filename}")

    return names


def _safe_csv_value(value):
    """Protect text fields from Excel formula interpretation."""

    if value is None:
        return ""

    if isinstance(value, str):
        stripped = value.lstrip()

        if stripped.startswith(("=", "+", "-", "@")):
            return "'" + value

    return value


def _make_csv(records, archive_names):
    """Create detections CSV with UTF-8 BOM and semicolon delimiter."""

    output = io.StringIO(newline="")

    writer = csv.DictWriter(
        output,
        fieldnames=CSV_COLUMNS,
        delimiter=";",
        extrasaction="ignore",
    )

    writer.writeheader()

    for result, archive_path in zip(records, archive_names):
        detections = result.get("detections", [])

        base_row = {
            "image_name": result.get("image_name", ""),
            "output_path": archive_path,
        }

        if not detections:
            writer.writerow({
                key: _safe_csv_value(value)
                for key, value in base_row.items()
            })
            continue

        for detection in detections:
            bbox = detection.get("bbox", [])

            if len(bbox) != 4:
                raise ValueError(
                    "Некорректные координаты рамки у снимка "
                    f"{result.get('image_name', '')}."
                )

            class_id = detection.get("class_id")

            class_info = CLASSES.get(class_id)

            if class_info is None:
                class_label_ru = ""
            else:
                class_label_ru = class_info.label

            row = {
                **base_row,
                "class_id": class_id,
                "class_name": detection.get("class_name", ""),
                "class_label_ru": class_label_ru,
                "confidence": detection.get("confidence", ""),
                "x1": bbox[0],
                "y1": bbox[1],
                "x2": bbox[2],
                "y2": bbox[3],
            }

            writer.writerow({
                key: _safe_csv_value(value)
                for key, value in row.items()
            })

    return "\ufeff" + output.getvalue()


def _make_json(records, archive_names):
    """Create an independent JSON copy of exported results."""

    export_records = []

    for result, archive_path in zip(records, archive_names):
        record = copy.deepcopy(dict(result))
        record["output_path"] = archive_path
        export_records.append(record)

    return json.dumps(
        export_records,
        ensure_ascii=False,
        indent=4,
    )


def _create_archive_path():
    """Create a unique archive filename in the temporary directory."""

    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

    base_name = f"RoadVision_{timestamp}"
    temp_dir = Path(__import__("tempfile").gettempdir())

    candidate = temp_dir / f"{base_name}.zip"
    counter = 1

    while candidate.exists():
        candidate = temp_dir / f"{base_name}_{counter}.zip"
        counter += 1

    return candidate


def create_zip(
    records,
    project_root=PROJECT_ROOT,
    include_pdf=False,
    pdf_bytes=None,
    progress_callback=None,
):
    """Create a ZIP64 archive using the supplied ordered records."""

    if not records:
        raise ValueError(
            "Невозможно создать архив: список фотографий пуст."
        )

    if include_pdf and pdf_bytes is None:
        raise ValueError(
            "Для добавления PDF сначала необходимо сформировать отчёт."
        )

    archive_names = _get_archive_names(records)

    image_paths = [
        _resolve_image_path(
            result["output_path"],
            project_root,
        )
        for result in records
    ]

    archive_path = _create_archive_path()

    try:
        with zipfile.ZipFile(
            archive_path,
            mode="x",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=6,
            allowZip64=True,
        ) as archive:

            total = len(records)

            for index, (image_path, archive_name) in enumerate(
                zip(image_paths, archive_names),
                start=1,
            ):
                info = zipfile.ZipInfo.from_file(
                    image_path,
                    arcname=archive_name,
                )

                info.compress_type = zipfile.ZIP_STORED

                with image_path.open("rb") as source:
                    with archive.open(info, "w") as destination:
                        shutil.copyfileobj(
                            source,
                            destination,
                            length=1024 * 1024,
                        )

                if progress_callback:
                    progress_callback(index / total * 0.8)

            archive.writestr(
                "results.json",
                _make_json(records, archive_names),
            )

            archive.writestr(
                "detections.csv",
                _make_csv(records, archive_names).encode("utf-8-sig"),
            )

            if include_pdf:
                archive.writestr(
                    "report.pdf",
                    pdf_bytes,
                    compress_type=zipfile.ZIP_STORED,
                )

            if progress_callback:
                progress_callback(1.0)

        return archive_path

    except Exception:
        archive_path.unlink(missing_ok=True)
        raise


def count_export_detections(records):
    """Count detections in the selected records."""

    return sum(
        len(result.get("detections", []))
        for result in records
    )
