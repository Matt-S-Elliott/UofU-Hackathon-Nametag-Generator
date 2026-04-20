from __future__ import annotations

import csv
import io
from pathlib import Path

from .models import CsvLoadResult, ImportedRow


EXPECTED_COLUMNS = ["name", "title", "image_path"]


def _clean(value: str | None) -> str:
    return (value or "").strip()


def _parse_rows(
    reader: csv.DictReader,
    csv_path: Path,
    source_dir: Path | None,
) -> CsvLoadResult:
    if reader.fieldnames is None:
        raise ValueError("CSV file is missing a header row.")

    columns = [column.strip() for column in reader.fieldnames]
    if "name" not in columns:
        raise ValueError("CSV file must include a 'name' column.")

    rows: list[ImportedRow] = []
    seen_names: dict[str, int] = {}

    for row_index, raw_row in enumerate(reader, start=2):
        name = _clean(raw_row.get("name"))
        title = _clean(raw_row.get("title"))
        image_path = _clean(raw_row.get("image_path"))
        errors: list[str] = []
        warnings: list[str] = []

        if not name:
            errors.append("Missing required name.")

        key = name.casefold()
        if name:
            if key in seen_names:
                errors.append(
                    f"Duplicate name. First seen on CSV line {seen_names[key]}."
                )
            else:
                seen_names[key] = row_index

        resolved_image_path: str | None = None
        if image_path:
            raw_image_path = Path(image_path).expanduser()
            if raw_image_path.is_absolute():
                candidate = raw_image_path
                resolved_image_path = str(candidate.resolve())
                if not candidate.exists():
                    errors.append(f"Image not found: {candidate}")
                elif not candidate.is_file():
                    errors.append(f"Image path is not a file: {candidate}")
            elif source_dir is not None:
                candidate = (source_dir / raw_image_path).resolve()
                resolved_image_path = str(candidate)
                if not candidate.exists():
                    errors.append(f"Image not found: {candidate}")
                elif not candidate.is_file():
                    errors.append(f"Image path is not a file: {candidate}")
            else:
                errors.append(
                    "Relative image_path values require importing from a folder so the image filename can be resolved."
                )

        rows.append(
            ImportedRow(
                index=row_index,
                name=name,
                title=title,
                image_path=image_path,
                resolved_image_path=resolved_image_path,
                errors=errors,
                warnings=warnings,
            )
        )

    return CsvLoadResult(csv_path=csv_path, rows=rows, columns=columns)


def load_csv(csv_path: str) -> CsvLoadResult:
    path = Path(csv_path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"CSV file does not exist: {path}")
    if path.suffix.lower() != ".csv":
        raise ValueError("The selected file must be a .csv file.")

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return _parse_rows(reader, path, path.parent)


def load_csv_text(csv_text: str, file_name: str = "uploaded.csv") -> CsvLoadResult:
    return load_csv_text_with_source(csv_text, file_name=file_name, source_dir=None)


def load_csv_text_with_source(
    csv_text: str,
    file_name: str = "uploaded.csv",
    source_dir: str | Path | None = None,
) -> CsvLoadResult:
    csv_path = Path(file_name)
    if csv_path.suffix.lower() != ".csv":
        raise ValueError("The selected file must be a .csv file.")

    source = None
    if source_dir is not None:
        source = Path(source_dir).expanduser().resolve()

    handle = io.StringIO(csv_text)
    reader = csv.DictReader(handle)
    return _parse_rows(reader, csv_path, source)
