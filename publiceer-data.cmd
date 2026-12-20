@echo off
setlocal
cd /d "%~dp0"
title Avestaxo data publiceren

where python >nul 2>nul
if errorlevel 1 (
    where py >nul 2>nul
    if errorlevel 1 (
        echo.
        echo [FOUT] Python 3 is niet gevonden. Installeer Python en zorg dat python of py beschikbaar is.
        pause
        exit /b 1
    )
    set "PYTHON=py -3"
) else (
    set "PYTHON=python"
)

%PYTHON% -m scripts.data.publish
set "STATUS=%ERRORLEVEL%"
if not "%STATUS%"=="0" (
    echo.
    echo [FOUT] Publicatie is niet voltooid. Zie de foutmelding hierboven.
)
pause
exit /b %STATUS%
