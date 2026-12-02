"""Validation of the one-file college setup workbook."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from app.services.importers.people import (
    ID_ALIASES,
    NAME_ALIASES,
    ImportFileError,
    ImportProblem,
    PeopleReadResult,
    _collapse_name,
    _excel_id_text,
    _find_header,
    _headers_in_first_ten,
    _normalize_header,
    parse_people_file,
)

_EXAMPLE_MARKER = "example - delete"
_VALID_ROLES = {"HOD", "PROCTOR", "PRINCIPAL"}
_SPACES = re.compile(r"\s+")


@dataclass
class SetupWorkbookData:
    """Normalized workbook content, ready for validation and import."""

    department_code: str = ""
    department_name: str = ""
    students: list[dict[str, str]] = field(default_factory=list)
    teachers: list[dict[str, str]] = field(default_factory=list)
    roles: list[dict[str, str]] = field(default_factory=list)
    row_problems: list[ImportProblem] = field(default_factory=list)
    configuration_problems: list[ImportProblem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    numeric_ids: bool = False

    @property
    def problems(self) -> list[ImportProblem]:
        """Return diagnostics in the order the workbook is validated."""
        return [*self.configuration_problems, *self.row_problems]


def _is_example(row: list[Any]) -> bool:
    return any(_EXAMPLE_MARKER in str(value or "").casefold() for value in row)


def _read_settings(workbook: Any, result: SetupWorkbookData, path: Path) -> None:
    if "Settings" not in workbook.sheetnames:
        result.configuration_problems.append(ImportProblem("Settings", "Required worksheet is missing."))
        return
    sheet = workbook["Settings"]
    grid = [[cell.value for cell in row] for row in sheet.iter_rows()]
    header_row = None
    key_col = value_col = None
    for index, row in enumerate(grid[:10]):
        normalized = [_normalize_header(value) for value in row]
        if "key" in normalized and "value" in normalized:
            header_row = index
            key_col = normalized.index("key")
            value_col = normalized.index("value")
            break
    if header_row is None:
        result.configuration_problems.append(
            ImportProblem("Settings", "Expected two columns with the headers 'key' and 'value'.")
        )
        return

    values: dict[str, str] = {}
    for row_index in range(header_row + 1, len(grid)):
        row = grid[row_index]
        if _is_example(row) or all(value is None or str(value).strip() == "" for value in row):
            continue
        key = _normalize_header(row[key_col] if key_col is not None and key_col < len(row) else "")
        value = _collapse_name(row[value_col] if value_col is not None and value_col < len(row) else "")
        source_ref = f"Settings row {row_index + 1}"
        if key not in {"departmentcode", "departmentname"}:
            result.configuration_problems.append(
                ImportProblem(source_ref, "Setting key must be department_code or department_name.")
            )
            continue
        if not value or _EXAMPLE_MARKER in value.casefold():
            result.configuration_problems.append(ImportProblem(source_ref, "Replace the example with a real value."))
            continue
        if key in values:
            result.configuration_problems.append(ImportProblem(source_ref, f"Duplicate setting '{key}'."))
            continue
        values[key] = value

    result.department_code = values.get("departmentcode", "").strip().upper()
    result.department_name = values.get("departmentname", "").strip()
    if not result.department_code:
        result.configuration_problems.append(
            ImportProblem("Settings", "department_code is required.")
        )
    if not result.department_name:
        result.configuration_problems.append(
            ImportProblem("Settings", "department_name is required.")
        )


def _read_roles(workbook: Any, result: SetupWorkbookData, id_width: int | None) -> None:
    if "Roles" not in workbook.sheetnames:
        result.configuration_problems.append(ImportProblem("Roles", "Required worksheet is missing."))
        return
    sheet = workbook["Roles"]
    grid = [[cell.value for cell in row] for row in sheet.iter_rows()]
    header = None
    for row_index, row in enumerate(grid[:10]):
        normalized = [_normalize_header(value) for value in row]
        pno_col = next(
            (i for i, value in enumerate(normalized) if value in {_normalize_header(a) for a in ID_ALIASES["staff"]}),
            None,
        )
        name_col = next(
            (i for i, value in enumerate(normalized) if value in {_normalize_header(a) for a in NAME_ALIASES}),
            None,
        )
        role_col = next((i for i, value in enumerate(normalized) if value == "role"), None)
        if pno_col is not None and name_col is not None and role_col is not None:
            header = (row_index, pno_col, name_col, role_col)
            break
    if header is None:
        headers = ", ".join(_headers_in_first_ten(grid)) or "(none)"
        result.configuration_problems.append(
            ImportProblem("Roles", f"Expected PNO, Name, Role headers. Headers seen: {headers}.")
        )
        return

    header_row, pno_col, name_col, role_col = header
    seen_pnos: dict[str, str] = {}
    staff_aliases = {_normalize_header(alias) for alias in ID_ALIASES["staff"]}
    for row_index in range(header_row + 1, len(grid)):
        row = grid[row_index]
        if _is_example(row) or all(value is None or str(value).strip() == "" for value in row):
            continue
        source_ref = f"Roles row {row_index + 1}"
        pno_value = row[pno_col] if pno_col < len(row) else None
        name_value = row[name_col] if name_col < len(row) else None
        role_value = row[role_col] if role_col < len(row) else None
        cell = sheet.cell(row=row_index + 1, column=pno_col + 1)
        pno, was_numeric, error = _excel_id_text(pno_value, cell.number_format or "", source_ref)
        result.numeric_ids = result.numeric_ids or was_numeric
        if error:
            result.configuration_problems.append(ImportProblem(source_ref, error))
            continue
        if not pno:
            result.configuration_problems.append(ImportProblem(source_ref, "PNO is required."))
            continue
        pno = pno.upper()
        if id_width is not None and pno.isdigit():
            pno = pno.zfill(id_width)
        role = str(role_value or "").strip().upper()
        if role not in _VALID_ROLES:
            result.configuration_problems.append(
                ImportProblem(source_ref, "Role must be HOD, PROCTOR, or PRINCIPAL.")
            )
            continue
        if pno in seen_pnos:
            result.configuration_problems.append(
                ImportProblem(source_ref, f"Duplicate role PNO {pno}; first listed at {seen_pnos[pno]}.")
            )
            continue
        seen_pnos[pno] = source_ref
        result.roles.append(
            {
                "pno": pno,
                "name": _collapse_name(name_value),
                "role": role,
                "source_ref": source_ref,
            }
        )


def validate_setup_workbook(path: str | Path, *, id_width: int | None = None) -> SetupWorkbookData:
    """Read all setup sheets and return row and configuration diagnostics."""
    source = Path(path)
    result = SetupWorkbookData()
    try:
        workbook = load_workbook(source, data_only=True, read_only=False)
    except FileNotFoundError as exc:
        raise ImportFileError(ImportProblem(str(source), "File was not found.")) from exc
    except Exception as exc:
        raise ImportFileError(ImportProblem(str(source), f"Could not read the Excel workbook: {exc}")) from exc
    try:
        _read_settings(workbook, result, source)
        for sheet_name, kind, target in (
            ("Students", "student", result.students),
            ("Teachers", "staff", result.teachers),
        ):
            if sheet_name not in workbook.sheetnames:
                result.configuration_problems.append(
                    ImportProblem(sheet_name, "Required worksheet is missing.")
                )
                continue
            try:
                parsed: PeopleReadResult = parse_people_file(
                    source, kind, sheet=sheet_name, id_width=id_width  # type: ignore[arg-type]
                )
                for row in parsed.rows:
                    worksheet_row = row["source_ref"].rsplit(" row ", 1)[-1]
                    if int(worksheet_row) < 1:
                        continue
                    # The setup template marks all demonstration rows so they never become accounts.
                    cell_row = int(worksheet_row)
                    sheet = workbook[sheet_name]
                    if any(_EXAMPLE_MARKER in str(cell.value or "").casefold() for cell in sheet[cell_row]):
                        continue
                    target.append(row)
                result.row_problems.extend(parsed.problems)
                result.numeric_ids = result.numeric_ids or parsed.numeric_ids
            except ImportFileError as exc:
                result.configuration_problems.extend(exc.problems)

        _read_roles(workbook, result, id_width)
    finally:
        workbook.close()

    _validate_cross_sheet(result)
    _validate_role_rules(result)
    return result


def _validate_cross_sheet(result: SetupWorkbookData) -> None:
    student_rows = {row["id"]: row for row in result.students}
    teacher_rows = {row["id"]: row for row in result.teachers}
    for identifier in sorted(student_rows.keys() & teacher_rows.keys()):
        student = student_rows[identifier]
        teacher = teacher_rows[identifier]
        result.row_problems.append(
            ImportProblem(student["source_ref"], f"ID {identifier} also appears as a staff PNO at {teacher['source_ref']}.")
        )
        result.row_problems.append(
            ImportProblem(teacher["source_ref"], f"ID {identifier} also appears as a student USN at {student['source_ref']}.")
        )
        result.students.remove(student)
        result.teachers.remove(teacher)


def _validate_role_rules(result: SetupWorkbookData) -> None:
    staff_pnos = {row["id"] for row in result.teachers}
    role_counts = {role: [row for row in result.roles if row["role"] == role] for role in _VALID_ROLES}
    for role in ("HOD", "PRINCIPAL"):
        if len(role_counts[role]) != 1:
            result.configuration_problems.append(
                ImportProblem("Roles", f"Exactly one {role} is required; found {len(role_counts[role])}.")
            )
    if not role_counts["PROCTOR"]:
        result.warnings.append("No PROCTOR is configured; academic complaints will have no current Proctor.")

    for row in result.roles:
        if row["role"] in {"HOD", "PROCTOR"} and row["pno"] not in staff_pnos:
            result.configuration_problems.append(
                ImportProblem(row["source_ref"], f"{row['role']} PNO {row['pno']} must appear in Teachers.")
            )
        if row["role"] == "PRINCIPAL" and row["pno"] not in staff_pnos and not row["name"]:
            result.configuration_problems.append(
                ImportProblem(row["source_ref"], "Principal Name is required when this PNO is not in Teachers.")
            )
