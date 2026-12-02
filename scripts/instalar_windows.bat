@echo off
setlocal EnableDelayedExpansion
title DBMover - instalacao
cd /d "%~dp0.."

echo ============================================================
echo  DBMover - instalacao no Windows
echo ============================================================
echo.

rem --- 1. encontrar Python -------------------------------------------------
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo [ERRO] Python nao encontrado.
    echo Instale o Python 3.10+ em https://www.python.org/downloads/windows/
    echo e marque "Add python.exe to PATH".
    pause
    exit /b 1
)
echo Python: 
%PY% --version
echo.

rem --- 2. ambiente virtual -------------------------------------------------
set "VENV=%USERPROFILE%\.dbmover\venv"
if not exist "%VENV%\Scripts\python.exe" (
    echo A criar ambiente virtual em %VENV% ...
    %PY% -m venv "%VENV%" || (echo [ERRO] falha ao criar o venv & pause & exit /b 1)
) else (
    echo Ambiente virtual ja existe: %VENV%
)

echo A instalar dependencias ...
"%VENV%\Scripts\python.exe" -m pip install --upgrade pip --quiet
"%VENV%\Scripts\python.exe" -m pip install --quiet fdb tkinterdnd2
"%VENV%\Scripts\python.exe" -m pip install --quiet psycopg2-binary pymysql pyodbc
if errorlevel 1 (
    echo [AVISO] alguns drivers opcionais nao foram instalados - Firebird/SQLite continuam a funcionar.
)

rem --- 3. fbclient.dll -----------------------------------------------------
set "FB="
if exist "%ProgramFiles%\Firebird\Firebird_3_0\fbclient.dll" set "FB=%ProgramFiles%\Firebird\Firebird_3_0"
if exist "%ProgramFiles%\Firebird\Firebird_2_5\fbclient.dll" set "FB=%ProgramFiles%\Firebird\Firebird_2_5"
if exist "%ProgramFiles%\Firebird\Firebird_4_0\fbclient.dll" set "FB=%ProgramFiles%\Firebird\Firebird_4_0"
if exist "%ProgramFiles(x86)%\Firebird\Firebird_2_5\fbclient.dll" set "FB=%ProgramFiles(x86)%\Firebird\Firebird_2_5"
if defined FB (
    echo Firebird encontrado em %FB%
    if not exist "%~dp0..\fbclient.dll" (
        copy /y "%FB%\fbclient.dll" "%~dp0..\" >nul 2>nul
        if not exist "%~dp0..\fbclient.dll" (
            echo [AVISO] nao foi possivel copiar fbclient.dll - indique o caminho no campo "fbclient".
        ) else (
            echo fbclient.dll copiado para a pasta do programa.
        )
    )
    if exist "%FB%\intl" if not exist "%~dp0..\intl" (
        xcopy /y /i /q "%FB%\intl" "%~dp0..\intl" >nul 2>nul
    )
) else (
    echo [AVISO] Firebird nao encontrado em Program Files.
    echo         Se for usar Firebird, indique o caminho da fbclient.dll no programa.
)

rem --- 4. atalho no Menu Iniciar ------------------------------------------
set "LNK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\DBMover.lnk"
powershell -NoProfile -Command ^
  "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%LNK%');" ^
  "$s.TargetPath='%~dp0..\scripts\executar.bat';" ^
  "$s.WorkingDirectory='%~dp0..';" ^
  "$s.IconLocation='%~dp0..\scripts\dbmover.ico';" ^
  "$s.Description='DBMover - transferencia de dados entre bancos';" ^
  "$s.Save()" >nul 2>nul
if exist "%LNK%" (echo Atalho criado no Menu Iniciar.) else (echo [AVISO] nao foi possivel criar o atalho.)

echo.
echo ============================================================
echo  Instalacao concluida. Abra "DBMover" no Menu Iniciar
echo  ou execute scripts\executar.bat
echo ============================================================
pause
