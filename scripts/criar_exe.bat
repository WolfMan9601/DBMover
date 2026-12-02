@echo off
setlocal EnableDelayedExpansion
title DBMover - criar executavel
cd /d "%~dp0.."
set "VENV=%USERPROFILE%\.dbmover\venv"
if not exist "%VENV%\Scripts\python.exe" (
    echo A executar a instalacao primeiro...
    call "%~dp0instalar_windows.bat"
)
"%VENV%\Scripts\python.exe" -m pip install --quiet tkinterdnd2 || (
    echo [AVISO] tkinterdnd2 nao instalado: a app abre sem arrastar ficheiros.
)
echo A instalar o PyInstaller...
"%VENV%\Scripts\python.exe" -m pip install --quiet pyinstaller || (echo [ERRO] pip install pyinstaller & pause & exit /b 1)
echo A compilar (pode demorar 1-2 minutos)...
"%VENV%\Scripts\pyinstaller.exe" --noconfirm --clean build\dbmover.spec
if errorlevel 1 (
    echo [ERRO] falha na compilacao - veja as mensagens acima.
    pause
    exit /b 1
)
echo.
echo Pronto: dist\DBMover\DBMover.exe   (pasta dist\DBMover e o programa completo)
echo        dist\DBMover-CLI\dbmover-cli.exe (linha de comandos)

rem --- instalador Windows (Inno Setup), se estiver instalado -----------------
set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if defined ISCC (
    for /f "tokens=3" %%v in ('findstr /c:"__version__" dbmover\__init__.py') do set "VERRAW=%%v"
    set VER=!VERRAW:"=!
    echo A criar o instalador DBMover_Setup_!VER!.exe ...
    "%ISCC%" /DAppVersion=!VER! scripts\DBMover.iss
    if exist dist_instalador\DBMover_Setup_!VER!.exe (
        echo Pronto: dist_instalador\DBMover_Setup_!VER!.exe
        explorer dist_instalador
        pause
        exit /b 0
    )
    echo [AVISO] o Inno Setup falhou; fica apenas a pasta dist\DBMover.
) else (
    echo Para um instalador Setup.exe, instale o Inno Setup 6:
    echo    winget install JRSoftware.InnoSetup
    echo e volte a executar este script.
)
explorer dist
pause
