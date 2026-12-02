@echo off
setlocal
set "ROOT=%~dp0.."
pushd "%ROOT%\backend"
.venv\Scripts\python.exe -m pytest
if errorlevel 1 goto :fail
popd
call npm --prefix "%ROOT%\frontend" run build
if errorlevel 1 exit /b 1
echo Backend tests and frontend build passed.
exit /b 0
:fail
popd
exit /b 1
