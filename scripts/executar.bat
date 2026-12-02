@echo off
cd /d "%~dp0.."
set "VENV=%USERPROFILE%\.dbmover\venv"
if exist "dist\DBMover\DBMover.exe" (
    start "" "dist\DBMover\DBMover.exe"
    exit /b 0
)
if not exist "%VENV%\Scripts\pythonw.exe" (
    echo DBMover ainda nao esta instalado. A executar instalar_windows.bat ...
    call "%~dp0instalar_windows.bat"
)
start "" "%VENV%\Scripts\pythonw.exe" "main.py"
