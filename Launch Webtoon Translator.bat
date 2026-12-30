@echo off
cd /d "%~dp0"
set "PY=%~dp0motor\ballontrans_pylibs_win\python.exe"
if exist "%PY%" (
  "%PY%" "%~dp0app\bootstrap.py"
  if errorlevel 1 pause
) else (
  echo Translation engine was not found. The motor folder must be next to the app.
  pause
)
