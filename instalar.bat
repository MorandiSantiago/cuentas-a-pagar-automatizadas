@echo off
chcp 65001 > nul
setlocal EnableExtensions
cd /d "%~dp0"
title Cuentas a pagar - Instalación

echo.
echo ============================================================
echo   Cuentas a pagar automatizadas - Instalación
echo ============================================================
echo.

rem --- 1. Buscar Python 3.12 o 3.13 -------------------------------------------
set "PY="
if defined CP_PYTHON (
    set "PY=%CP_PYTHON%"
    call :verificar_version || goto :version_sin_soporte
    goto :python_ok
)
for %%V in (3.12 3.13) do (
    if not defined PY (
        py -%%V -c "import sys" > nul 2>&1 && set "PY=py -%%V"
    )
)
if not defined PY (
    python -c "import sys; sys.exit(0 if sys.version_info[:2] in ((3, 12), (3, 13)) else 3)" > nul 2>&1 && set "PY=python"
)
if not defined PY goto :sin_python

:python_ok
for /f "delims=" %%v in ('%PY% -c "import sys; print(sys.version.split()[0])"') do set "VERSION=%%v"
echo [OK] Python %VERSION% encontrado.

rem --- 2. Verificar que la ruta de la carpeta no sea demasiado larga ----------
rem Windows no admite rutas de más de 260 caracteres (salvo que estén habilitadas las
rem rutas largas) y algunos archivos del programa quedan ~110 caracteres más adentro.
for /f "delims=" %%n in ('%PY% -c "import os; print(len(os.getcwd()))"') do set "LARGO=%%n"
%PY% -c "import os, sys, winreg as w; ok = len(os.getcwd()) <= 120; ok = ok or w.QueryValueEx(w.OpenKey(w.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Control\FileSystem'), 'LongPathsEnabled')[0] == 1; sys.exit(0 if ok else 1)" > nul 2>&1
if errorlevel 1 goto :ruta_larga

rem --- 3. Crear (o reparar) el entorno del programa ---------------------------
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys" > nul 2>&1
    if errorlevel 1 (
        echo [..] El entorno anterior no funciona ^(¿se movió la carpeta?^). Se vuelve a crear.
        rmdir /s /q ".venv"
    )
)
if not exist ".venv\Scripts\python.exe" (
    echo [..] Creando el entorno del programa en la carpeta .venv ...
    %PY% -m venv ".venv"
    if errorlevel 1 goto :error_venv
)

rem --- 4. Instalar el programa y sus dependencias -----------------------------
echo [..] Instalando el programa. Necesita conexión a internet y puede tardar unos minutos...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --quiet .
if errorlevel 1 goto :error_pip
if not exist ".venv\Scripts\cuentas-pagar.exe" goto :error_pip
echo [OK] Programa instalado.

rem --- 5. Carpetas de trabajo -------------------------------------------------
call :carpeta "mis-facturas" "Copiá en esta carpeta los PDF de las facturas de proveedores."
call :carpeta "mis-datos-erp" "Copiá en esta carpeta las exportaciones del ERP (ver la carpeta plantillas)."
call :carpeta "historico" "Opcional: copiá acá los facturas.csv de períodos YA CERRADOS (nunca el del período actual), para detectar facturas que ya se cargaron antes."
call :carpeta "resultados" "Acá quedan los reportes. Se crean al procesar."

echo.
echo ============================================================
echo   Listo. Próximos pasos:
echo   1. Copiá los PDF de facturas en la carpeta "mis-facturas".
echo   2. Hacé doble clic en procesar-facturas.bat
echo ============================================================
goto :fin

rem --- Subrutinas -------------------------------------------------------------
:verificar_version
%PY% -c "import sys; sys.exit(0 if sys.version_info[:2] in ((3, 12), (3, 13)) else 3)" > nul 2>&1
exit /b %errorlevel%

:carpeta
if not exist "%~1\" mkdir "%~1"
if not exist "%~1\LEEME.txt" > "%~1\LEEME.txt" echo %~2
exit /b 0

rem --- Errores ----------------------------------------------------------------
:sin_python
set "OTRA="
for /f "tokens=2" %%v in ('python --version 2^>nul') do set "OTRA=%%v"
if not defined OTRA for /f "tokens=2" %%v in ('py --version 2^>nul') do set "OTRA=%%v"
echo [ERROR] No se encontró Python 3.12 ni 3.13.
if defined OTRA echo         Se encontró Python %OTRA%, que este programa no soporta.
echo.
echo   Qué hacer:
echo   1. Entrá a https://www.python.org/downloads/ y bajá Python 3.12 o 3.13.
echo   2. Al instalar, marcá la casilla "Add python.exe to PATH".
echo   3. Cerrá esta ventana y volvé a hacer doble clic en instalar.bat
echo   Guía paso a paso: docs\guia-paso-a-paso.md
goto :fin_error

:version_sin_soporte
echo [ERROR] El Python indicado en CP_PYTHON (%CP_PYTHON%) no es la versión 3.12 ni la 3.13.
echo         Este programa necesita Python 3.12 o 3.13. Ver docs\guia-paso-a-paso.md
goto :fin_error

:ruta_larga
echo [ERROR] La carpeta del programa está en una ruta demasiado larga (%LARGO% caracteres; el máximo es 120):
echo         %CD%
echo.
echo   Windows no admite rutas de más de 260 caracteres y algunos archivos del programa no entrarían.
echo   Qué hacer:
echo   1. Mové la carpeta a una ruta corta, por ejemplo C:\cuentas-a-pagar\
echo      (mejor fuera de OneDrive y del Escritorio).
echo   2. Hacé doble clic de nuevo en instalar.bat desde la nueva ubicación.
goto :fin_error

:error_venv
echo [ERROR] No se pudo crear el entorno del programa.
echo         Probá descomprimir el ZIP en una ruta simple, como C:\cuentas-a-pagar\
goto :fin_error

:error_pip
echo [ERROR] No se pudo instalar el programa. Revisá el mensaje de arriba. Las causas más comunes:
echo         - Sin conexión a internet: conectate y volvé a hacer doble clic en instalar.bat
echo         - Carpeta dentro de OneDrive o con una ruta larga: mové la carpeta a C:\cuentas-a-pagar\
echo         - Un antivirus bloqueó la instalación: probá de nuevo o consultá con sistemas.
goto :fin_error

:fin_error
echo.
if not defined CP_SIN_PAUSA pause
exit /b 1

:fin
echo.
if not defined CP_SIN_PAUSA pause
exit /b 0
