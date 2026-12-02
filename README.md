# AI-Based College Complaint Management System

Monorepo starter for the complaint tracking platform. It records, routes, and tracks complaints; it does not resolve them. Product and security rules are in [AGENTS.md](AGENTS.md); the supplied use case document is extracted to [docs/requirements.md](docs/requirements.md).

## Requirements

- Python 3.11+
- Node.js 20+
- npm

## One-click setup

Windows: run `scripts\setup.bat` (or double-click it).

macOS/Linux: run `bash scripts/setup.sh` from the repo root.

## Start the app

Windows: run `scripts\start.bat`. It opens separate terminal windows for the API and Vite frontend.

macOS/Linux: run `bash scripts/start.sh`. It starts both services in the background and writes logs/PIDs under `.run/`.

Both start scripts apply pending Alembic migrations before launching the API. To migrate manually, run `python -m alembic upgrade head` from `backend/`.

The API health endpoint is `http://127.0.0.1:8000/health`, and the frontend is `http://127.0.0.1:5173`.

## Test/build

Windows: run `scripts\test.bat`.

macOS/Linux: run `bash scripts/test.sh`.

The test script runs the backend pytest suite and builds the frontend. Equivalent Make targets are `make setup`, `make start`, and `make test` (macOS/Linux).

## Initial college data and accounts

Run `scripts/make-template.bat` on Windows or `bash scripts/make-template.sh` on macOS/Linux to create `data/college_data_TEMPLATE.xlsx`. Fill its Settings, Students, Teachers and Roles sheets, remove the example rows, and save a copy as `data/college_data.xlsx`. Use only fake data in `data/sample_college_data.xlsx` while learning the flow.

Run `scripts/load-data.bat` or `bash scripts/load-data.sh`. The helper validates the workbook first, shows errors without changing the database, then asks before applying it. New accounts receive random temporary passwords. An Excel file is always created; the A4 printable slips PDF is skipped with `--no-slips`. The files are placed in `data/`, permission-restricted where supported, and contain plaintext passwords. Hand them out privately and delete the files afterward. Existing account passwords are preserved on repeat imports.

To try the fake setup safely first, run `python -m app.cli load-all ../data/sample_college_data.xlsx --dry-run` from `backend/`. A dry run checks and reports the sample without writing to the database.

Useful commands (run from `backend/` after setup; see `python -m app.cli --help`):

```text
python -m app.cli load-all ../data/college_data.xlsx --dry-run
python -m app.cli create-department --code CSE --name "Computer Science"
python -m app.cli import-students ../data/students.docx --department CSE
python -m app.cli import-teachers ../data/teachers.xlsx --department CSE
python -m app.cli set-hod --pno T001
python -m app.cli change-hod --department CSE --new-pno T002
python -m app.cli create-principal --pno P001 --name "Principal Name"
python -m app.cli replace-principal --new-pno P002 --former-principal-department CSE
python -m app.cli assign-proctors --auto --department CSE
python -m app.cli reset-password --login-id 1CC26IS001
python -m app.cli regenerate-passwords --role ALL
```

`replace-principal` requires `--former-principal-department` because the former Principal must become a staff account, and all non-Principal accounts require a department. The choice of department is explicit so the tool does not assign one silently. Separate roster readers accept `.xlsx`, `.xlsm`, `.docx` and UTF-8 `.csv`; `.xls`, `.doc` and `.pdf` are rejected with conversion guidance.
