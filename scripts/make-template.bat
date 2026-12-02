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
backend\.venv\Scripts\python.exe -m app.cli make-template --output data/college_data_TEMPLATE.xlsx
set "RC=%ERRORLEVEL%"
popd
exit /b %RC%
