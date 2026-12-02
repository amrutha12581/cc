@echo off
setlocal
set "ROOT=%~dp0.."
pushd "%ROOT%"
python -m venv backend\.venv || goto :fail
backend\.venv\Scripts\python.exe -m pip install --upgrade pip || goto :fail
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt || goto :fail
pushd "%ROOT%\backend"
.venv\Scripts\python.exe -m app.ai.train || goto :fail
popd
npm --prefix frontend install || goto :fail
popd
echo Campus Care setup completed.
exit /b 0
:fail
popd
echo Setup failed. Check that Python 3.11+ and Node.js/npm are installed.
exit /b 1
