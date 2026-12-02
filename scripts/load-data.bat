@echo off
setlocal
set "ROOT=%~dp0.."
pushd "%ROOT%"
set "PYTHONPATH=%ROOT%\backend"
if not exist "backend\.venv\Scripts\python.exe" (
  echo Run scripts\setup.bat first.
  popd
  exit /b 1
)
if not exist "data\college_data.xlsx" (
  echo Missing data\college_data.xlsx. Copy your completed workbook there first.
  popd
  exit /b 2
)
backend\.venv\Scripts\python.exe -m app.cli load-all data/college_data.xlsx --dry-run
if errorlevel 1 goto :fail
set /p "ANSWER=Validation passed. Load this data now? (y/n): "
if /i not "%ANSWER%"=="y" goto :cancel
pushd "%ROOT%\backend"
"%ROOT%\backend\.venv\Scripts\python.exe" -m alembic upgrade head
if errorlevel 1 goto :fail_backend
set "PYTHONPATH=%ROOT%\backend"
"%ROOT%\backend\.venv\Scripts\python.exe" -m app.cli load-all ..\data\college_data.xlsx --out-dir ..\data
set "RC=%ERRORLEVEL%"
popd
popd
exit /b %RC%
:fail_backend
popd
goto :fail
:cancel
echo No changes made.
popd
exit /b 0
:fail
echo Validation failed; no changes were made.
popd
exit /b 2
