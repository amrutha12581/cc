"""Prompt 3 coverage for file import and account setup workflows."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from openpyxl import Workbook
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from typer.testing import CliRunner

from app.core.security import hash_password, verify_password
from app.models import Complaint, Department, ProctorAssignment, StaffProfile, StudentProfile, User
from app.models.enums import AIStatus, ComplaintCategory, ComplaintStatus, Priority, UserRole
from app.services.accounts import (
    AccountSetupError, auto_assign_proctors, create_department, create_principal,
    import_people, replace_principal, reset_password, set_hod, set_proctor,
)
from app.services.importers.people import ImportFileError, NumericIdentifierWarning, parse_people_file, read_people_file
from app.services.importers.setup_workbook import validate_setup_workbook
from app import cli


def test_header_aliases_and_numeric_identifier_warning(tmp_path):
    path = tmp_path / "students.csv"
    path.write_text("Register Number,Full Name\n123456,Example Student\n", encoding="utf-8")
    parsed = parse_people_file(path, "student", id_width=8)
    assert parsed.rows[0]["id"] == "00123456"
    assert parsed.numeric_ids is False

    book = Workbook()
    sheet = book.active
    sheet.append(["U.S.N", "Student Name"])
    sheet.append([123456, "Numeric Student"])
    numeric = tmp_path / "numeric.xlsx"
    book.save(numeric)
    parsed = parse_people_file(numeric, "student", id_width=8)
    assert parsed.rows[0]["id"] == "00123456"
    assert parsed.numeric_ids is True
    with pytest.warns(NumericIdentifierWarning, match="Some IDs were numeric; if any ID starts with 0"):
        read_people_file(numeric, "student", id_width=8)


def test_scientific_ids_and_unsupported_extensions_are_rejected(tmp_path):
    path = tmp_path / "unsafe.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.append(["USN", "Name"])
    sheet.append(["1.2E+08", "Unsafe"])
    book.save(path)
    with pytest.raises(ImportFileError, match="Scientific-notation"):
        read_people_file(path, "student")
    for suffix in (".xls", ".doc", ".pdf"):
        with pytest.raises(ImportFileError, match="Save As"):
            read_people_file(tmp_path / f"legacy{suffix}", "student")


def test_roster_duplicates_and_cross_sheet_usn_pno_collision_are_reported(tmp_path):
    duplicate = tmp_path / "duplicates.csv"
    duplicate.write_text("USN,Name\nabc1,One\nABC1,Two\n", encoding="utf-8")
    with pytest.raises(ImportFileError, match="Duplicate USN ABC1"):
        read_people_file(duplicate, "student")

    root = __import__("pathlib").Path(__file__).resolve().parents[2]
    source = root / "data" / "sample_college_data.xlsx"
    target = tmp_path / "collision.xlsx"
    book = load_workbook(source)
    book["Teachers"]["A2"] = "1CC26IS001"
    book.save(target)
    parsed = validate_setup_workbook(target)
    assert any("also appears as a staff PNO" in problem.message for problem in parsed.row_problems)


def test_docx_reader_combines_tables_and_reports_missing_table(tmp_path):
    from docx import Document

    path = tmp_path / "multi.docx"
    document = Document()
    for headers, values in ((("USN", "Name"), ("A001", "Alpha")), (("USN", "Name"), ("A002", "Beta"))):
        table = document.add_table(rows=1, cols=2)
        for cell, value in zip(table.rows[0].cells, headers):
            cell.text = value
        for cell, value in zip(table.add_row().cells, values):
            cell.text = value
    merged = document.add_table(rows=1, cols=3)
    for cell, value in zip(merged.rows[0].cells, ("USN", "Name", "Notes")):
        cell.text = value
    merged.add_row().cells[0].text = "A003"
    merged.rows[1].cells[1].text = "Gamma"
    merged.rows[1].cells[1].merge(merged.rows[1].cells[2])
    document.save(path)
    assert [row["id"] for row in read_people_file(path, "student")] == ["A001", "A002", "A003"]

    empty = Document()
    empty.add_paragraph("no roster here")
    no_table = tmp_path / "no-table.docx"
    empty.save(no_table)
    with pytest.raises(ImportFileError, match="No tables found"):
        read_people_file(no_table, "student")


def test_sample_workbook_validates_without_database_changes():
    root = __import__("pathlib").Path(__file__).resolve().parents[2]
    data = validate_setup_workbook(root / "data" / "sample_college_data.xlsx")
    assert len(data.students) == 10
    assert len(data.teachers) == 5
    assert len(data.roles) == 4
    assert data.problems == []


def test_load_all_dry_run_and_real_import_are_atomic_and_idempotent(fresh_db, tmp_path, monkeypatch):
    root = __import__("pathlib").Path(__file__).resolve().parents[2]
    sample = root / "data" / "sample_college_data.xlsx"
    factory = sessionmaker(bind=fresh_db, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(cli, "SessionLocal", factory)
    runner = CliRunner()
    dry = runner.invoke(cli.app, ["load-all", str(sample), "--dry-run", "--out-dir", str(tmp_path)])
    assert dry.exit_code == 0, dry.output
    with factory() as session:
        assert session.scalar(select(Department)) is None

    loaded = runner.invoke(cli.app, ["load-all", str(sample), "--out-dir", str(tmp_path)])
    assert loaded.exit_code == 0, loaded.output
    with factory() as session:
        users = session.scalars(select(User).order_by(User.login_id)).all()
        assert len(users) == 15
        hashes = {user.login_id: user.password_hash for user in users}
        assert session.scalar(select(Department).where(Department.code == "SAMPLE")) is not None
    credential_file = next(tmp_path.glob("generated_credentials_*.xlsx"))
    workbook = load_workbook(credential_file, data_only=True)
    rows = list(workbook.active.iter_rows(min_row=2, values_only=True))
    assert len(rows) == 15
    assert workbook.active.freeze_panes == "A2"
    assert all(row[4] and verify_password(row[4], hashes[row[0]]) for row in rows)
    assert next(tmp_path.glob("credential_slips_*.pdf")).is_file()

    rerun = runner.invoke(cli.app, ["load-all", str(sample), "--out-dir", str(tmp_path)])
    assert rerun.exit_code == 0, rerun.output
    with factory() as session:
        assert {user.login_id: user.password_hash for user in session.scalars(select(User)).all()} == hashes


def test_invalid_setup_workbook_with_skip_does_not_change_database(fresh_db, tmp_path, monkeypatch):
    book = Workbook()
    book.active.title = "Settings"
    book.active.append(["Key", "Value"])
    book.active.append(["department_code", "EXAMPLE - delete"])
    book.active.append(["department_name", "EXAMPLE - delete"])
    book.create_sheet("Students").append(["USN", "Name"])
    book.create_sheet("Teachers").append(["PNO", "Name"])
    book.create_sheet("Roles").append(["PNO", "Name", "Role"])
    path = tmp_path / "invalid.xlsx"
    book.save(path)
    factory = sessionmaker(bind=fresh_db)
    monkeypatch.setattr(cli, "SessionLocal", factory)
    result = CliRunner().invoke(cli.app, ["load-all", str(path), "--skip-bad-rows", "--out-dir", str(tmp_path)])
    assert result.exit_code == 2
    assert "No changes were made" in result.output
    with factory() as session:
        assert session.scalar(select(Department)) is None
        assert session.scalar(select(User)) is None


def test_import_is_idempotent_and_new_password_is_hashed(db_session, tmp_path):
    create_department(db_session, "SCI", "Science")
    roster = tmp_path / "staff.csv"
    roster.write_text("PNO,Name\nT009,Example Teacher\n", encoding="utf-8")
    count, generated, _ = import_people(db_session, roster, "staff", "SCI")
    assert count == 1 and len(generated) == 1
    user = db_session.scalar(select(User).where(User.login_id == "T009"))
    assert user and user.password_hash != generated[0].password
    assert verify_password(generated[0].password, user.password_hash)
    count, generated_again, _ = import_people(db_session, roster, "staff", "SCI")
    assert count == 1 and generated_again == []
    assert len(db_session.scalars(select(User).where(User.login_id == "T009")).all()) == 1


def test_hod_change_demotes_previous_hod_and_reassigns_open_complaint(db_session):
    department = create_department(db_session, "ENG", "Engineering")
    old = User(login_id="H001", name="Old HOD", password_hash="hash", role=UserRole.HOD, department_id=department.id)
    new = User(login_id="H002", name="New HOD", password_hash="hash", role=UserRole.STAFF, department_id=department.id)
    submitter = User(login_id="S001", name="Student", password_hash="hash", role=UserRole.STUDENT, department_id=department.id)
    db_session.add_all([old, new, submitter])
    db_session.flush()
    db_session.add(StaffProfile(user_id=old.id, pno="H001"))
    db_session.add(StaffProfile(user_id=new.id, pno="H002"))
    db_session.add(StudentProfile(user_id=submitter.id, usn="S001"))
    complaint = Complaint(
        complaint_code="CMP-2026-000001", complainant_id=submitter.id,
        complainant_role=UserRole.STUDENT, title="Leak", description="Water leak",
        selected_category=ComplaintCategory.DEPARTMENT, mismatch_flag=False,
        department_id=department.id, assigned_authority_id=old.id,
        status=ComplaintStatus.PENDING, ai_status=AIStatus.FAILED,
        ai_priority=Priority.MEDIUM, initial_priority=Priority.MEDIUM,
        current_priority=Priority.MEDIUM, priority_score=0.0, version=1,
        created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc),
    )
    db_session.add(complaint)
    db_session.flush()
    set_hod(db_session, "H002", "ENG", change=True)
    db_session.refresh(complaint)
    db_session.refresh(old)
    assert old.role == UserRole.STAFF
    assert complaint.assigned_authority_id == new.id


def test_principal_replacement_requires_former_department_and_transfers_role(db_session):
    department = create_department(db_session, "ART", "Arts")
    old = User(login_id="P001", name="Former Principal", password_hash="hash", role=UserRole.PRINCIPAL, department_id=None)
    new = User(login_id="P002", name="Next Principal", password_hash="hash", role=UserRole.STAFF, department_id=department.id)
    db_session.add_all([old, new])
    db_session.flush()
    db_session.add_all([StaffProfile(user_id=old.id, pno="P001"), StaffProfile(user_id=new.id, pno="P002")])
    with pytest.raises(AccountSetupError, match="former-principal-department"):
        replace_principal(db_session, "P002")
    replace_principal(db_session, "P002", "ART")
    db_session.refresh(old)
    db_session.refresh(new)
    assert old.role == UserRole.STAFF and old.department_id == department.id
    assert new.role == UserRole.PRINCIPAL and new.department_id is None


def test_proctor_assignments_auto_balance_and_password_reset(db_session):
    department = create_department(db_session, "BUS", "Business")
    proctors = []
    for index in (1, 2):
        user = User(login_id=f"T{index:03d}", name=f"Teacher {index}", password_hash="hash", role=UserRole.PROCTOR, department_id=department.id)
        db_session.add(user)
        db_session.flush()
        db_session.add(StaffProfile(user_id=user.id, pno=user.login_id))
        proctors.append(user)
    students = []
    for index in range(1, 6):
        user = User(login_id=f"B{index:03d}", name=f"Student {index}", password_hash=hash_password("OldPassword123"), role=UserRole.STUDENT, department_id=department.id)
        db_session.add(user)
        db_session.flush()
        db_session.add(StudentProfile(user_id=user.id, usn=user.login_id))
        students.append(user)
    assert auto_assign_proctors(db_session, department_code="BUS") == 5
    active = db_session.scalars(select(ProctorAssignment).where(ProctorAssignment.is_active.is_(True))).all()
    assert len(active) == 5
    # Reassignment ends the prior dated assignment before inserting the new active row.
    set_proctor(db_session, proctors[0].login_id, students[0].login_id)
    assignments = db_session.scalars(select(ProctorAssignment).where(ProctorAssignment.student_id == students[0].id)).all()
    assert len([row for row in assignments if row.is_active]) == 1
    assert len(assignments) == 2
    credential = reset_password(db_session, students[0].login_id)
    db_session.refresh(students[0])
    assert verify_password(credential.password, students[0].password_hash)
    assert not verify_password("OldPassword123", students[0].password_hash)
    assert students[0].must_change_password is True
