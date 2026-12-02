@echo off
setlocal
set "ROOT=%~dp0.."
if not exist "%ROOT%\backend\.venv\Scripts\python.exe" (
  echo Run scripts\setup.bat first.
  exit /b 1
)
if not exist "%ROOT%\frontend\node_modules" (
  echo Run scripts\setup.bat first.
  exit /b 1
)
pushd "%ROOT%\backend"
.venv\Scripts\python.exe -m alembic upgrade head
if errorlevel 1 (
  popd
  echo Database migration failed; the services were not started.
  exit /b 1
)
popd
start "Campus Care API" cmd /k "cd /d ""%ROOT%\backend"" ^&^& ""%ROOT%\backend\.venv\Scripts\python.exe"" -m uvicorn app.main:app --reload"
start "Campus Care Frontend" cmd /k "cd /d ""%ROOT%\frontend"" ^&^& npm run dev"
echo Backend: http://127.0.0.1:8000/health
