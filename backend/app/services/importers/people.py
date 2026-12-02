"""Robust readers for student and staff roster files."""
from __future__ import annotations

import csv
import math
import re
import warnings
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal
import unicodedata

from docx import Document
from openpyxl import load_workbook

PeopleKind = Literal["student", "staff"]

ID_ALIASES: dict[PeopleKind, tuple[str, ...]] = {
    "student": (
        "usn",
        "u.s.n",
        "university seat number",
        "reg no",
        "register number",
        "roll no",
    ),
    "staff": (
        "pno",
        "p.no",
        "p no",
        "personal number",
        "staff id",
        "employee id",
    ),
}
NAME_ALIASES = ("name", "student name", "staff name", "full name")
_SCIENTIFIC_TEXT = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)[eE][+-]?\d+$")
_SCIENTIFIC_FORMAT = re.compile(r"[0#?](?:\.[0#?]+)?[Ee][+-]?[0#]+")
_SPACES = re.compile(r"\s+")


class NumericIdentifierWarning(UserWarning):
    """Warning emitted once when an Excel ID cell was numeric."""


@dataclass(frozen=True)
class ImportProblem:
    """A non-secret validation message tied to its source row."""

    source_ref: str
    message: str

    def __str__(self) -> str:
        return f"{self.source_ref}: {self.message}"


class ImportFileError(ValueError):
    """An import-file error with all discovered row and header problems."""

    def __init__(self, problems: list[ImportProblem] | ImportProblem | str):
        if isinstance(problems, str):
            self.problems = [ImportProblem("file", problems)]
        elif isinstance(problems, ImportProblem):
            self.problems = [problems]
        else:
            self.problems = problems
        super().__init__("\n".join(str(problem) for problem in self.problems))


@dataclass
class PeopleReadResult:
    """Rows and diagnostics parsed from one people file."""

    rows: list[dict[str, str]] = field(default_factory=list)
    problems: list[ImportProblem] = field(default_factory=list)
    headers_seen: list[str] = field(default_factory=list)
    numeric_ids: bool = False


def _normalize_header(value: Any) -> str:
    raw = unicodedata.normalize("NFKD", str(value or "")).casefold()
    return "".join(character for character in raw if character.isalnum())


def _normalized_aliases(aliases: tuple[str, ...]) -> set[str]:
    return {_normalize_header(alias) for alias in aliases}


def _find_header(
    grid: list[list[Any]], kind: PeopleKind, *, first_ten_only: bool
) -> tuple[int, int, int] | None:
    aliases = _normalized_aliases(ID_ALIASES[kind])
    names = _normalized_aliases(NAME_ALIASES)
    search = grid[:10] if first_ten_only else grid
    for row_index, row in enumerate(search):
        normalized = [_normalize_header(cell) for cell in row]
        id_index = next((i for i, cell in enumerate(normalized) if cell in aliases), None)
        name_index = next((i for i, cell in enumerate(normalized) if cell in names), None)
        if id_index is not None and name_index is not None and id_index != name_index:
            return row_index, id_index, name_index
    return None


def _headers_in_first_ten(grid: list[list[Any]]) -> list[str]:
    found: list[str] = []
    for row in grid[:10]:
        for cell in row:
            text = str(cell or "").strip()
            if text and text not in found:
                found.append(text)
    return found


def accepted_headers(kind: PeopleKind) -> str:
    """Describe the accepted ID and name headings for error messages."""
    id_label = "USN" if kind == "student" else "PNO"
    return f"{id_label}: {', '.join(ID_ALIASES[kind])}; Name: {', '.join(NAME_ALIASES)}"


def _collapse_name(value: Any) -> str:
    return _SPACES.sub(" ", str(value or "")).strip()


def _excel_id_text(value: Any, number_format: str, source_ref: str) -> tuple[str | None, bool, str | None]:
    """Return (text ID, was numeric, error) without silently mangling IDs."""
    if value is None:
        return None, False, None
    if isinstance(value, bool):
        return None, False, "ID values must be text or integer-valued numbers."
    if isinstance(value, int):
        if _SCIENTIFIC_FORMAT.search(number_format or ""):
            return None, False, "Scientific-notation IDs are unsafe; format the column as Text and re-enter the ID."
        return str(value), True, None
    if isinstance(value, (float, Decimal)):
        number = float(value)
        if not math.isfinite(number):
            return None, True, "ID must be a finite integer value."
        if _SCIENTIFIC_FORMAT.search(number_format or "") or "e" in str(value).casefold():
            return None, False, "Scientific-notation IDs are unsafe; format the column as Text and re-enter the ID."
        if not number.is_integer():
            return None, True, "ID numeric cells must contain an integer-valued number."
        return str(int(number)), True, None
    text_value = str(value).strip()
    if _SCIENTIFIC_TEXT.fullmatch(text_value):
        return None, False, "Scientific-notation IDs are unsafe; format the column as Text and re-enter the ID."
    return (text_value or None), False, None


def _parse_grid(
    grid: list[list[Any]],
    kind: PeopleKind,
    source_name: str,
    *,
    first_ten_only: bool,
    id_width: int | None,
    excel_number_formats: dict[tuple[int, int], str] | None = None,
) -> PeopleReadResult:
    result = PeopleReadResult(headers_seen=_headers_in_first_ten(grid))
    header = _find_header(grid, kind, first_ten_only=first_ten_only)
    if header is None:
        expected = accepted_headers(kind)
        seen = ", ".join(result.headers_seen) or "(no non-empty cells in the first 10 rows)"
        result.problems.append(
            ImportProblem(
                source_name,
                f"No recognisable headers found. Headers seen: {seen}. Accepted headings: {expected}.",
            )
        )
        return result

    header_row, id_column, name_column = header
    seen_ids: dict[str, str] = {}
    for row_index in range(header_row + 1, len(grid)):
        row = grid[row_index]
        id_value = row[id_column] if id_column < len(row) else None
        name_value = row[name_column] if name_column < len(row) else None
        if all(cell is None or str(cell).strip() == "" for cell in row):
            continue
        source_ref = f"{source_name} row {row_index + 1}"
        number_format = (excel_number_formats or {}).get((row_index, id_column), "")
        id_text, was_numeric, error = _excel_id_text(id_value, number_format, source_ref)
        result.numeric_ids = result.numeric_ids or was_numeric
        if error:
            result.problems.append(ImportProblem(source_ref, error))
            continue
        name = _collapse_name(name_value)
        if id_text is None:
            result.problems.append(ImportProblem(source_ref, "ID is required."))
            continue
        if not name:
            result.problems.append(ImportProblem(source_ref, "Name is required."))
            continue

        normalized_id = id_text.upper()
        if id_width is not None and normalized_id.isdigit():
            normalized_id = normalized_id.zfill(id_width)
        if normalized_id in seen_ids:
            result.problems.append(
                ImportProblem(
                    source_ref,
                    f"Duplicate {('USN' if kind == 'student' else 'PNO')} {normalized_id}; first seen at {seen_ids[normalized_id]}.",
                )
            )
            continue
        seen_ids[normalized_id] = source_ref
        result.rows.append({"id": normalized_id, "name": name, "source_ref": source_ref})
    return result


def _workbook_grid(path: Path, sheet: str | None, kind: PeopleKind, id_width: int | None) -> PeopleReadResult:
    workbook = load_workbook(path, read_only=False, data_only=True, keep_vba=path.suffix.casefold() == ".xlsm")
    try:
        selected = None
        if sheet is not None:
            if sheet not in workbook.sheetnames:
                raise ImportFileError(
                    ImportProblem(str(path), f"Sheet '{sheet}' was not found. Available sheets: {', '.join(workbook.sheetnames)}.")
                )
            selected = workbook[sheet]
        else:
            selected = next(
                (ws for ws in workbook.worksheets if any(any(cell.value is not None for cell in row) for row in ws.iter_rows())),
                None,
            )
        if selected is None:
            raise ImportFileError(ImportProblem(str(path), "The workbook has no sheets with data."))
        grid: list[list[Any]] = []
        formats: dict[tuple[int, int], str] = {}
        for row_index, row in enumerate(selected.iter_rows()):
            values = [cell.value for cell in row]
            grid.append(values)
            for column_index, cell in enumerate(row):
                if cell.value is not None:
                    formats[(row_index, column_index)] = cell.number_format or ""
        if not any(any(value is not None for value in row) for row in grid):
            raise ImportFileError(ImportProblem(f"{path} [{selected.title}]", "The selected sheet has no data."))
        return _parse_grid(
            grid,
            kind,
            f"{path.name} [{selected.title}]",
            first_ten_only=True,
            id_width=id_width,
            excel_number_formats=formats,
        )
    finally:
        workbook.close()


def _unique_docx_cells(row: Any) -> list[str]:
    """Read one Word row while de-duplicating horizontally merged cells."""
    values: list[str] = []
    seen: set[int] = set()
    for cell in row.cells:
        key = id(cell._tc)
        if key not in seen:
            seen.add(key)
            values.append(cell.text)
        else:
            # Keep the column slot while treating repeated merged content as empty.
            values.append("")
    return values


def _docx_grid(path: Path, kind: PeopleKind, id_width: int | None) -> PeopleReadResult:
    document = Document(path)
    if not document.tables:
        kind_text = "USN, Name" if kind == "student" else "PNO, Name"
        raise ImportFileError(
            ImportProblem(
                str(path),
                f"No tables found. Put the data in a table with the columns ({kind_text}).",
            )
        )

    combined = PeopleReadResult()
    found_header = False
    seen_ids: dict[str, str] = {}
    for table_number, table in enumerate(document.tables, start=1):
        grid = [_unique_docx_cells(row) for row in table.rows]
        combined.headers_seen.extend(
            header for header in _headers_in_first_ten(grid) if header not in combined.headers_seen
        )
        header = _find_header(grid, kind, first_ten_only=False)
        if header is None:
            continue
        found_header = True
        header_row, id_column, name_column = header
        for row_index in range(header_row + 1, len(grid)):
            row = grid[row_index]
            id_value = row[id_column] if id_column < len(row) else None
            name_value = row[name_column] if name_column < len(row) else None
            if all(not str(cell or "").strip() for cell in row):
                continue
            source_ref = f"{path.name} table {table_number} row {row_index + 1}"
            id_text, _was_numeric, error = _excel_id_text(id_value, "", source_ref)
            if error:
                combined.problems.append(ImportProblem(source_ref, error))
                continue
            name = _collapse_name(name_value)
            if id_text is None:
                combined.problems.append(ImportProblem(source_ref, "ID is required."))
                continue
            if not name:
                combined.problems.append(ImportProblem(source_ref, "Name is required."))
                continue
            normalized_id = id_text.upper()
            if id_width is not None and normalized_id.isdigit():
                normalized_id = normalized_id.zfill(id_width)
            if normalized_id in seen_ids:
                combined.problems.append(
                    ImportProblem(
                        source_ref,
                        f"Duplicate {('USN' if kind == 'student' else 'PNO')} {normalized_id}; first seen at {seen_ids[normalized_id]}.",
                    )
                )
                continue
            seen_ids[normalized_id] = source_ref
            combined.rows.append({"id": normalized_id, "name": name, "source_ref": source_ref})

    if not found_header:
        seen = ", ".join(combined.headers_seen) or "(no non-empty table cells)"
        raise ImportFileError(
            ImportProblem(
                str(path),
                f"No table has recognisable headers. Headers seen: {seen}. Accepted headings: {accepted_headers(kind)}.",
            )
        )
    return combined


def parse_people_file(
    path: str | Path,
    kind: PeopleKind,
    sheet: str | None = None,
    *,
    id_width: int | None = None,
) -> PeopleReadResult:
    """Parse a supported roster file without suppressing row-level problems."""
    source = Path(path)
    if kind not in ID_ALIASES:
        raise ValueError("kind must be 'student' or 'staff'.")
    if id_width is not None and id_width <= 0:
        raise ValueError("id_width must be a positive integer.")
    suffix = source.suffix.casefold()
    if suffix in {".xls", ".doc", ".pdf"}:
        replacement = ".xlsx" if suffix == ".xls" else ".docx"
        raise ImportFileError(
            ImportProblem(
                str(source),
                f"{suffix} files are not supported. Open it and use Save As -> {replacement}.",
            )
        )
    if not source.is_file():
        raise ImportFileError(ImportProblem(str(source), "File was not found."))
    if suffix in {".xlsx", ".xlsm"}:
        return _workbook_grid(source, sheet, kind, id_width)
    if suffix == ".docx":
        return _docx_grid(source, kind, id_width)
    if suffix == ".csv":
        try:
            with source.open("r", encoding="utf-8-sig", newline="") as stream:
                grid = [list(row) for row in csv.reader(stream)]
        except UnicodeDecodeError as exc:
            raise ImportFileError(ImportProblem(str(source), "CSV must be UTF-8 encoded.")) from exc
        return _parse_grid(
            grid,
            kind,
            source.name,
            first_ten_only=True,
            id_width=id_width,
        )
    raise ImportFileError(
        ImportProblem(str(source), "Supported formats are .xlsx, .xlsm, .docx, and .csv.")
    )


def read_people_file(
    path: str | Path,
    kind: PeopleKind,
    sheet: str | None = None,
    *,
    id_width: int | None = None,
) -> list[dict[str, str]]:
    """Read and validate a roster, returning normalized text IDs and source refs."""
    result = parse_people_file(path, kind, sheet, id_width=id_width)
    if result.numeric_ids:
        warnings.warn(
            "Some IDs were numeric; if any ID starts with 0, format the column as Text and re-enter it",
            NumericIdentifierWarning,
            stacklevel=2,
        )
    if result.problems:
        raise ImportFileError(result.problems)
    return result.rows
