@echo off
chcp 65001 > nul
setlocal EnableExtensions
cd /d "%~dp0"
title Cuentas a pagar - Procesar facturas

echo.
echo ============================================================
echo   Cuentas a pagar - Paso 1: leer las facturas (PDF)
echo ============================================================
echo.

set "PROGRAMA=%~dp0.venv\Scripts\cuentas-pagar.exe"
set "ENTRADA=%~dp0mis-facturas"
set "SALIDA=%~dp0resultados\facturas"

if not exist "%PROGRAMA%" (
    echo [ERROR] El programa no está instalado.
    echo         Hacé doble clic en instalar.bat y después volvé a intentar.
    goto :fin_error
)
if not exist "%ENTRADA%\" mkdir "%ENTRADA%"
dir /b /s "%ENTRADA%\*.pdf" > nul 2>&1
if errorlevel 1 (
    echo [ERROR] No hay archivos PDF en la carpeta "mis-facturas".
    echo         Copiá ahí las facturas de proveedores y volvé a hacer doble clic.
    goto :fin_error
)

rem Facturas ya cargadas en períodos anteriores: todos los .csv de la carpeta "historico"
set "HISTORICO="
if exist "%~dp0historico\" (
    for /f "delims=" %%F in ('dir /b /s "%~dp0historico\*.csv" 2^>nul') do call :agregar_historico "%%F"
)
if defined HISTORICO echo [..] Se van a comparar contra las facturas de la carpeta "historico".

echo [..] Leyendo las facturas. Puede tardar unos segundos por archivo...
echo.
if defined HISTORICO (
    "%PROGRAMA%" procesar "%ENTRADA%" --salida "%SALIDA%" --historico %HISTORICO%
) else (
    "%PROGRAMA%" procesar "%ENTRADA%" --salida "%SALIDA%"
)
if errorlevel 1 (
    echo.
    echo [ERROR] El proceso terminó con un error. Revisá el mensaje de arriba.
    goto :fin_error
)

echo.
echo ============================================================
echo   Listo. Abrí la carpeta resultados\facturas:
echo   - reporte.xlsx: hoja "Facturas" (en rojo, las que hay que revisar)
echo     y hoja "Excepciones" (el motivo de cada una).
echo   Cómo leerlo: docs\guia-paso-a-paso.md
echo ============================================================
if not defined CP_SIN_ABRIR start "" explorer "%SALIDA%"
goto :fin

:agregar_historico
set HISTORICO=%HISTORICO% "%~1"
exit /b 0

:fin_error
echo.
if not defined CP_SIN_PAUSA pause
exit /b 1

:fin
echo.
if not defined CP_SIN_PAUSA pause
exit /b 0
