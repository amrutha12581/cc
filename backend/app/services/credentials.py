"""One-time account credentials exports."""
from __future__ import annotations

import os
import secrets
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

from app.core.security import hash_password

_SAFE = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz"
_DIGITS = "23456789"


def generate_password(length: int = 10) -> str:
    """Generate a strong, human-readable one-time password."""
    if length < 10:
        raise ValueError("Generated passwords must be at least 10 characters.")
    password = [secrets.choice(_LETTERS), secrets.choice(_DIGITS)]
    password.extend(secrets.choice(_SAFE) for _ in range(length - len(password)))
    secrets.SystemRandom().shuffle(password)
    return "".join(password)


@dataclass
class Credential:
    """Plaintext is held only in memory for a one-time export."""
    login_id: str
    name: str
    role: str
    password: str = field(repr=False)
    department: str = ""


def new_credential(login_id: str, name: str, role: str, department: str = "") -> tuple[Credential, str]:
    """Return a one-time printable credential and its database hash."""
    password = generate_password()
    return Credential(login_id, name, role, password, department), hash_password(password)


def write_credentials(credentials: list[Credential], directory: str | Path, *, prefix: str = "generated_credentials", pdf_prefix: str = "credential_slips", include_pdf: bool = True) -> tuple[Path, Path | None]:
    """Write an XLSX credential list and optionally printable A4 PDF."""
    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    xlsx = target / f"{prefix}.xlsx"
    pdf = target / f"{pdf_prefix}_{prefix.removeprefix('generated_credentials_')}.pdf" if include_pdf else None
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "One-time credentials"
    sheet.append(["Login ID", "Name", "Role", "Department", "Password"])
    for item in credentials:
        sheet.append([item.login_id, item.name, item.role, item.department, item.password])
    sheet.freeze_panes = "A2"
    sheet.print_title_rows = "1:1"
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.auto_filter.ref = sheet.dimensions
    for column, width in {"A": 20, "B": 32, "C": 18, "D": 24, "E": 24}.items():
        sheet.column_dimensions[column].width = width
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.data_type = "s"
            cell.number_format = "@"
    workbook.save(xlsx)
    if pdf:
        from reportlab.platypus import Paragraph

        styles = getSampleStyleSheet()
        slips = []
        for item in credentials:
            text = ("<b>AI-Based College Complaint Management System</b><br/>"
                    f"Name: {escape(item.name)}<br/>Login ID: {escape(item.login_id)}<br/>Role: {escape(item.role)}<br/>"
                    f"Department: {escape(item.department)}<br/>Password: {escape(item.password)}<br/>"
                    "Change your password after first login")
            slips.append(Paragraph(text, styles["BodyText"]))
        grid = [slips[index:index + 2] for index in range(0, len(slips), 2)]
        if grid and len(grid[-1]) == 1:
            grid[-1].append("")
        table = Table(grid, colWidths=[269, 269], rowHeights=None)
        table.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), .8, colors.HexColor("#17324d")),
            ("INNERGRID", (0, 0), (-1, -1), .5, colors.HexColor("#aab4be")),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 12),
            ("RIGHTPADDING", (0, 0), (-1, -1), 12),
            ("TOPPADDING", (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ]))
        SimpleDocTemplate(str(pdf), pagesize=A4, leftMargin=28, rightMargin=28, topMargin=32, bottomMargin=32).build([table])
    try:
        for path in (xlsx, pdf):
            if path is None:
                continue
            if os.name == "nt":
                account_result = subprocess.run(["whoami"], capture_output=True, text=True, check=False)
                account = account_result.stdout.strip()
                if account_result.returncode or not account:
                    raise RuntimeError("Could not identify the current Windows user to secure credentials files.")
                result = subprocess.run(
                    ["icacls", str(path), "/inheritance:r", "/grant:r", f"{account}:(F)", "NT AUTHORITY\\SYSTEM:(F)"],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if result.returncode:
                    raise RuntimeError(f"Could not restrict permissions on {path}; protect and remove the credential file manually.")
            else:
                os.chmod(path, 0o600)
    except Exception:
        xlsx.unlink(missing_ok=True)
        if pdf:
            pdf.unlink(missing_ok=True)
        raise
    return xlsx, pdf
