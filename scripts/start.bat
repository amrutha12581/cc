
@echo off
setlocal

for %%I in ("%~dp0..") do set "ROOT=%%~fI"

echo Project root: %ROOT%

if not exist "%ROOT%\backend\.venv\Scripts\python.exe" (
    echo Backend dependencies missing. Run setup.bat first.
    pause
    exit /b 1
)

if not exist "%ROOT%\frontend\node_modules" (
    echo Frontend dependencies missing. Run setup.bat first.
    pause
    exit /b 1
)

pushd "%ROOT%\backend"
.venv\Scripts\python.exe -m alembic upgrade head

if errorlevel 1 (
    popd
    echo Database migration failed.
    pause
    exit /b 1
)
popd

start "Campus Care API" cmd /k "cd /d ""%ROOT%\backend"" && ""%ROOT%\backend\.venv\Scripts\python.exe"" -m uvicorn app.main:app --reload"

start "Campus Care Frontend" cmd /k "cd /d ""%ROOT%\frontend"" && npm run dev"

echo Backend: http://127.0.0.1:8000
echo Frontend: Check the Vite URL in its terminal.
