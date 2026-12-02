"""Command-line tools for loading the initial college accounts safely."""
from __future__ import annotations

import json
import secrets
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path

import typer
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.deps import SessionLocal
from app.models import Department, StaffProfile, User
from app.models.enums import UserRole
from app.services.accounts import (
    AccountSetupError, auto_assign_proctors, create_department, create_principal,
    import_people, replace_principal, reset_password, set_hod, set_proctor,
    unset_proctor, unset_proctor_account,
)
from app.services.credentials import Credential, new_credential, write_credentials
from app.services.importers.people import ImportFileError, parse_people_file, read_people_file
from app.services.importers.setup_workbook import validate_setup_workbook
from app.services.ai_service import process_failed_ai
from app.services.priority_service import reassess_all

app = typer.Typer(no_args_is_help=True, help="Manage Campus Care department and account setup.")
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
imports = typer.Typer(no_args_is_help=True, help="Import student and staff rosters.")
proctors = typer.Typer(no_args_is_help=True, help="Manage dated student-Proctor assignments.")
app.add_typer(imports, name="imports")
app.add_typer(proctors, name="proctors")


def _credentials_out(items: list[Credential], out_dir: Path, *, include_pdf: bool = True) -> None:
    if not items:
        typer.echo("No new passwords were generated.")
        return
    paths = _write_credential_files(items, out_dir, include_pdf=include_pdf)
    _report_credentials(paths)


def _write_credential_files(items: list[Credential], out_dir: Path, *, include_pdf: bool) -> tuple[Path, Path | None]:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + f"_{secrets.token_hex(3)}Z"
    return write_credentials(items, out_dir, prefix=f"generated_credentials_{stamp}", include_pdf=include_pdf)


def _report_credentials(paths: tuple[Path, Path | None]) -> None:
    xlsx, pdf = paths
    typer.echo(f"One-time credentials saved to: {xlsx}" + (f" and {pdf}" if pdf else ""))
    if pdf:
        typer.echo("These files contain plaintext passwords. Print and hand out the slips, then delete both files. Never share or commit them; passwords are not printed or logged.")
    else:
        typer.echo("This file contains plaintext passwords. Hand them out privately, then delete it. Never share or commit it; passwords are not printed or logged.")


def _print_problems(problems) -> None:
    for problem in problems:
        typer.echo(f"ERROR: {problem}", err=True)


@app.command("make-template")
def make_template(output: Path = typer.Option(DEFAULT_DATA_DIR / "college_data_TEMPLATE.xlsx", "--output")) -> None:
    """Create the editable Excel setup workbook with instructions and examples."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    output.parent.mkdir(parents=True, exist_ok=True)
    book = Workbook()
    readme = book.active
    readme.title = "READ ME"
    for line in [
        ["Campus Care college setup workbook"],
        ["1. Fill Settings with department_code and department_name."],
        ["2. Add Students (USN, Name) and Teachers (PNO, Name). IDs should be Text."],
        ["3. In Roles, list exactly one HOD, one Principal, and any number of Proctors."],
        ["4. Delete each EXAMPLE - delete row before loading."],
        ["5. Keep the generated credentials files private; users should change passwords."],
        ["Supported: .xlsx/.xlsm, .docx, .csv; .xls/.doc/.pdf are not supported."],
    ]:
        readme.append(line)
    settings = book.create_sheet("Settings")
    settings.append(["Key", "Value"])
    settings.append(["department_code", "EXAMPLE - delete"])
    settings.append(["department_name", "EXAMPLE - delete"])
    students = book.create_sheet("Students")
    students.append(["USN", "Name"])
    students.append(["EXAMPLE - delete", "EXAMPLE - delete"])
    students.append(["EXAMPLE - delete", "EXAMPLE - delete"])
    teachers = book.create_sheet("Teachers")
    teachers.append(["PNO", "Name"])
    teachers.append(["EXAMPLE - delete", "EXAMPLE - delete"])
    teachers.append(["EXAMPLE - delete", "EXAMPLE - delete"])
    roles = book.create_sheet("Roles")
    roles.append(["PNO", "Name", "Role"])
    roles.append(["EXAMPLE - delete", "EXAMPLE - delete", "EXAMPLE - delete"])
    roles.append(["EXAMPLE - delete", "EXAMPLE - delete", "EXAMPLE - delete"])
    roles.add_data_validation(DataValidation(type="list", formula1='"HOD,PROCTOR,PRINCIPAL"', allow_blank=False))
    roles.data_validations.dataValidation[0].add("C2:C1000")
    for sheet in book.worksheets:
        sheet.freeze_panes = "A2"
        sheet.row_dimensions[1].font = Font(bold=True, color="FFFFFF")
        sheet.row_dimensions[1].fill = PatternFill("solid", fgColor="17324D")
        for column in "ABCD":
            sheet.column_dimensions[column].width = 30
    for sheet in (students, teachers, roles):
        for row in sheet.iter_rows(min_row=2, min_col=1, max_col=1):
            row[0].number_format = "@"
    book.save(output)
    typer.echo(f"Created template: {output}")


@app.command("create-department")
@app.command("department", hidden=True)
def department_command(code: str = typer.Option(..., "--code"), name: str = typer.Option(..., "--name")) -> None:
    """Create a department."""
    with SessionLocal.begin() as session:
        row = create_department(session, code, name)
        typer.echo(f"Created department {row.code} ({row.name}).")


@imports.command("students")
@app.command("import-students")
def import_students(file: Path = typer.Argument(..., exists=True), department: str = typer.Option(..., "--department"), id_width: int | None = typer.Option(None, "--id-width"), out_dir: Path = typer.Option(DEFAULT_DATA_DIR, "--out-dir")) -> None:
    """Import a student roster from Excel, Word, or CSV."""
    with SessionLocal.begin() as session:
        count, credentials, _ = import_people(session, file, "student", department, id_width=id_width)
    _credentials_out(credentials, out_dir)
    typer.echo(f"Imported {count} student rows.")


@imports.command("teachers")
@app.command("import-teachers")
def import_teachers(file: Path = typer.Argument(..., exists=True), department: str = typer.Option(..., "--department"), id_width: int | None = typer.Option(None, "--id-width"), out_dir: Path = typer.Option(DEFAULT_DATA_DIR, "--out-dir")) -> None:
    """Import a teacher roster from Excel, Word, or CSV."""
    with SessionLocal.begin() as session:
        count, credentials, _ = import_people(session, file, "staff", department, id_width=id_width)
    _credentials_out(credentials, out_dir)
    typer.echo(f"Imported {count} teacher rows.")


@app.command("load-all")
def load_all(file: Path = typer.Argument(...), dry_run: bool = typer.Option(False, "--dry-run"), skip_bad_rows: bool = typer.Option(False, "--skip-bad-rows"), no_slips: bool = typer.Option(False, "--no-slips"), out_dir: Path = typer.Option(DEFAULT_DATA_DIR, "--out-dir"), id_width: int | None = typer.Option(None, "--id-width")) -> None:
    """Validate and atomically load all sheets from the setup workbook."""
    try:
        data = validate_setup_workbook(file, id_width=id_width)
    except ImportFileError as exc:
        _print_problems(exc.problems)
        raise typer.Exit(2)
    except SQLAlchemyError:
        typer.echo("The database rejected the operation (for example, a duplicate ID or role constraint). No transaction changes were kept.", err=True)
        raise typer.Exit(2)
    for message in data.warnings:
        typer.echo(f"WARNING: {message}")
    if data.numeric_ids:
        typer.echo("WARNING: numeric ID cells were found; check leading zeros and use --id-width if needed.")
    typer.echo(
        f"Workbook check: {len(data.students)} students, {len(data.teachers)} teachers, "
        f"{len(data.roles)} role assignments, {len(data.problems)} problem(s)."
    )
    if data.configuration_problems or (data.row_problems and not skip_bad_rows):
        _print_problems(data.problems)
        typer.echo("No changes were made. Correct the workbook and run again.", err=True)
        raise typer.Exit(2)
    if skip_bad_rows:
        for problem in data.row_problems:
            typer.echo(f"SKIPPED: {problem}")
    if dry_run:
        typer.echo(f"Dry run passed: {len(data.students)} students, {len(data.teachers)} teachers, {len(data.roles)} role assignments. No changes were made.")
        return
    credentials: list[Credential] = []
    credential_paths: tuple[Path, Path | None] | None = None
    try:
        with SessionLocal.begin() as session:
            dept = session.scalar(select(Department).where(Department.code == data.department_code))
            if dept is None:
                dept = create_department(session, data.department_code, data.department_name)
            elif dept.name != data.department_name:
                dept.name = data.department_name
            for kind, rows in (("student", data.students), ("staff", data.teachers)):
                for row in rows:
                    count, generated = import_people_from_row(session, row, kind, dept.id)
                    if generated:
                        credentials.extend(generated)
            # Apply roles only after all staff accounts exist.
            for item in data.roles:
                person = session.scalar(select(User).where(User.login_id == item["pno"]))
                if person is None:
                    pno = item["pno"]
                    printable, password_hash = new_credential(pno, item["name"], item["role"])
                    credentials.append(printable)
                    person = User(login_id=pno, name=item["name"], password_hash=password_hash, role=UserRole.STAFF, department_id=dept.id, must_change_password=True)
                    session.add(person)
                    session.flush()
                    session.add(StaffProfile(user_id=person.id, pno=pno))
                if item["name"]:
                    person.name = item["name"]
                if item["role"] == "HOD":
                    set_hod(session, item["pno"], data.department_code)
                elif item["role"] == "PRINCIPAL":
                    current = session.scalar(select(User).where(User.role == UserRole.PRINCIPAL))
                    if current is None:
                        create_principal(session, item["pno"], item["name"] or None)
                    elif current.login_id != item["pno"]:
                        raise AccountSetupError("A different Principal is already configured; use replace-principal first.")
                elif item["role"] == "PROCTOR":
                    person.role = UserRole.PROCTOR
                for credential in credentials:
                    if credential.login_id == person.login_id:
                        credential.role = item["role"]
                        credential.department = "" if item["role"] == "PRINCIPAL" else data.department_code
            auto_assign_proctors(session, department_code=data.department_code)
            if credentials:
                credential_paths = _write_credential_files(credentials, out_dir, include_pdf=not no_slips)
    except Exception as exc:
        if credential_paths:
            for output in credential_paths:
                if output:
                    output.unlink(missing_ok=True)
        typer.echo(f"Load failed; transaction rolled back: {exc}", err=True)
        raise typer.Exit(2)
    if credential_paths:
        _report_credentials(credential_paths)
    else:
        typer.echo("No new passwords were generated.")
    typer.echo(f"Loaded {len(data.students)} students and {len(data.teachers)} teachers.")


def import_people_from_row(session, row: dict[str, str], kind: str, department_id: int):
    """Upsert one validated row while making a credential only for a new account."""
    from app.services.accounts import _credential_user
    from app.models import StudentProfile
    role = UserRole.STUDENT if kind == "student" else UserRole.STAFF
    user, credential = _credential_user(session, row["id"], row["name"], role, department_id)
    if kind == "student":
        profile = session.get(StudentProfile, user.id)
        if profile is None:
            session.add(StudentProfile(user_id=user.id, usn=row["id"]))
    else:
        profile = session.get(StaffProfile, user.id)
        if profile is None:
            session.add(StaffProfile(user_id=user.id, pno=row["id"]))
    return 1, [credential] if credential else []


@app.command("set-hod")
def set_hod_command(pno: str = typer.Option(..., "--pno"), department: str | None = typer.Option(None, "--department")) -> None:
    """Set the first HOD for a department."""
    with SessionLocal.begin() as session:
        staff = session.scalar(select(User).where(User.login_id == pno.upper()))
        if staff is None or staff.department_id is None:
            raise AccountSetupError("Staff account was not found or has no department.")
        dept = session.get(Department, staff.department_id)
        code = department.upper() if department else dept.code
        set_hod(session, pno, code)
    typer.echo(f"Set {pno.upper()} as HOD of {code}.")


@app.command("change-hod")
def change_hod_command(new_pno: str = typer.Option(..., "--new-pno", "--pno"), department: str = typer.Option(..., "--department")) -> None:
    """Replace the department HOD and reassign open complaints."""
    with SessionLocal.begin() as session:
        set_hod(session, new_pno, department, change=True)
    typer.echo(f"Changed HOD of {department.upper()} to {new_pno.upper()}.")


@app.command("create-principal")
def principal_command(pno: str = typer.Option(..., "--pno"), name: str | None = typer.Option(None, "--name")) -> None:
    """Promote an imported staff account to Principal."""
    with SessionLocal.begin() as session:
        create_principal(session, pno, name)
    typer.echo(f"Set {pno.upper()} as Principal.")


@app.command("replace-principal")
def replace_principal_command(pno: str = typer.Option(..., "--new-pno"), former_department: str | None = typer.Option(None, "--former-principal-department")) -> None:
    """Transfer Principal role and open complaints to another PNO."""
    with SessionLocal.begin() as session:
        replace_principal(session, pno, former_department)
    typer.echo(f"Replaced Principal with {pno.upper()}.")


@app.command("set-proctor")
@proctors.command("set")
def proctor_set(pno: str = typer.Option(..., "--pno"), usn: str = typer.Option(..., "--usn")) -> None:
    """Set a student's current Proctor."""
    with SessionLocal.begin() as session:
        set_proctor(session, pno, usn)
    typer.echo(f"Assigned {usn.upper()} to Proctor {pno.upper()}.")


@app.command("unset-proctor")
@proctors.command("unset")
def proctor_unset(pno: str = typer.Option(..., "--pno"), reassign_to: str | None = typer.Option(None, "--reassign-to"), usn: str | None = typer.Option(None, "--usn")) -> None:
    """Remove a Proctor role, optionally transferring their students."""
    with SessionLocal.begin() as session:
        if usn:
            unset_proctor(session, usn)
            count = 1
        else:
            count = unset_proctor_account(session, pno, reassign_to)
    typer.echo(f"Removed Proctor role for {pno.upper()}; transferred {count} student assignments.")


@app.command("assign-proctors")
def assign_proctors(auto: bool = typer.Option(False, "--auto"), department: str | None = typer.Option(None, "--department"), proctor_pno: str | None = typer.Option(None, "--proctor-pno"), students_file: Path | None = typer.Option(None, "--students-file"), id_width: int | None = typer.Option(None, "--id-width")) -> None:
    """Assign unassigned students evenly across department Proctors."""
    if not auto and not (proctor_pno and students_file):
        typer.echo("Use --auto --department CODE or provide --proctor-pno PNO --students-file FILE.", err=True)
        raise typer.Exit(2)
    with SessionLocal.begin() as session:
        if auto:
            count = auto_assign_proctors(session, department_code=department)
        else:
            rows = read_people_file(students_file, "student", id_width=id_width)
            for row in rows:
                set_proctor(session, proctor_pno, row["id"])
            count = len(rows)
    typer.echo(f"Created {count} Proctor assignments.")


@app.command("reset-password")
def reset_password_command(login_id: str = typer.Option(..., "--login-id"), out_dir: Path = typer.Option(DEFAULT_DATA_DIR, "--out-dir")) -> None:
    """Reset one password and save a one-time credential file."""
    with SessionLocal.begin() as session:
        credential = reset_password(session, login_id)
    _credentials_out([credential], out_dir)


@app.command("regenerate-passwords")
def regenerate_passwords(role: str = typer.Option("ALL", "--role"), out_dir: Path = typer.Option(DEFAULT_DATA_DIR, "--out-dir")) -> None:
    """Reset every account password and export the one-time credentials."""
    credentials = []
    with SessionLocal.begin() as session:
        normalized = role.upper()
        if normalized not in {"STUDENT", "STAFF", "ALL"}:
            raise AccountSetupError("--role must be STUDENT, STAFF, or ALL.")
        statement = select(User).order_by(User.login_id)
        users = session.scalars(statement).all()
        for user in users:
            if normalized == "STUDENT" and user.role != UserRole.STUDENT:
                continue
            if normalized == "STAFF" and user.role == UserRole.STUDENT:
                continue
            credentials.append(reset_password(session, user.login_id))
    _credentials_out(credentials, out_dir)


@app.command("run-reassessment")
def run_reassessment_command() -> None:
    """Retry failed AI classification and reassess unresolved priorities now."""
    with SessionLocal() as session:
        retried = process_failed_ai(session)
        changed = reassess_all(session)
    typer.echo(f"AI retries succeeded: {retried}; complaint priorities raised: {changed}.")


def main() -> None:
    """Entrypoint for the installed campus-care command."""
    try:
        app()
    except AccountSetupError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2)
    except ImportFileError as exc:
        _print_problems(exc.problems)
        raise typer.Exit(2)


if __name__ == "__main__":
    main()
