@echo off
title Adeet AI // Advanced AI Assistant by Adeet
color 0A
echo ========================================================
echo         Adeet AI — Advanced AI Assistant
echo             Creator: Adeet (14 y/o)
echo ========================================================
echo.

cd /d "%~dp0"
set "PY_EXE=C:\Users\ADEET\AppData\Local\Programs\Python\Python312\python.exe"

if exist "%PY_EXE%" (
    "%PY_EXE%" main.py
) else (
    python main.py
)

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [Adeet AI Alert] Process exited with error code %ERRORLEVEL%.
    pause
)
pause
