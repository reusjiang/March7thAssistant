@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
pushd "%~dp0"
if errorlevel 1 exit /b 1

set "PYTHON=python"
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"

rem Parse the entire block before Git can update this batch file.
setlocal EnableDelayedExpansion
(
    "%PYTHON%" -u tools\update_custom.py
    set "result=!errorlevel!"
    popd
    if /i not "%~1"=="--no-pause" pause
    exit /b !result!
)
