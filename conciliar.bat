@echo off
chcp 65001 > nul
setlocal EnableExtensions
cd /d "%~dp0"
title Cuentas a pagar - Control de 3 vías

rem ============================================================================
rem  Tolerancias (se pueden cambiar con el Bloc de notas; usar punto decimal)
rem  - TOL_PRECIO_PCT:   suba de precio tolerada, en %%
rem  - TOL_PRECIO_MONTO: suba tolerada por línea, en la moneda de la OC.
rem                      Conviene actualizarla por inflación.
rem  - TOL_CANTIDAD_PCT: exceso tolerado sobre lo pedido, en %%
rem  - TOL_TOTAL:        diferencia de redondeo tolerada en el total
rem ============================================================================
set "TOL_PRECIO_PCT=2"
set "TOL_PRECIO_MONTO=1000"
set "TOL_CANTIDAD_PCT=0"
set "TOL_TOTAL=0.05"

echo.
echo ============================================================
echo   Cuentas a pagar - Paso 2: control de 3 vías
echo   (factura contra orden de compra y recepción)
echo ============================================================
echo.

set "PROGRAMA=%~dp0.venv\Scripts\cuentas-pagar.exe"
set "ENTRADA=%~dp0mis-datos-erp"
set "FACTURAS=%~dp0resultados\facturas\facturas.csv"
set "SALIDA=%~dp0resultados\conciliacion"

if not exist "%PROGRAMA%" (
    echo [ERROR] El programa no está instalado.
    echo         Hacé doble clic en instalar.bat y después volvé a intentar.
    goto :fin_error
)
if not exist "%FACTURAS%" (
    echo [ERROR] Todavía no se leyeron las facturas.
    echo         Primero hacé doble clic en procesar-facturas.bat
    goto :fin_error
)
if not exist "%ENTRADA%\" mkdir "%ENTRADA%"

echo [..] Tolerancias: precio %TOL_PRECIO_PCT% %% y %TOL_PRECIO_MONTO% por línea; cantidad %TOL_CANTIDAD_PCT% %%; total %TOL_TOTAL%
echo [..] Comparando facturas, órdenes de compra y recepciones...
echo.
"%PROGRAMA%" conciliar "%ENTRADA%" --facturas "%FACTURAS%" --salida "%SALIDA%" --tol-precio-pct %TOL_PRECIO_PCT% --tol-precio-monto %TOL_PRECIO_MONTO% --tol-cantidad-pct %TOL_CANTIDAD_PCT% --tol-total %TOL_TOTAL%
if errorlevel 1 (
    echo.
    echo [ERROR] No se pudo hacer el control. Revisá el mensaje de arriba.
    echo         En la carpeta "mis-datos-erp" tienen que estar ordenes_compra, recepciones
    echo         y facturas_lineas ^(en .csv o .xlsx^). Hay modelos vacíos en la carpeta "plantillas".
    goto :fin_error
)

echo.
echo ============================================================
echo   Listo. Abrí la carpeta resultados\conciliacion:
echo   - tres_vias.xlsx: hoja "Documentos" (en rojo, las facturas retenidas
echo     y su motivo) y hoja "Excepciones" (detalle y fila de origen).
echo   Cómo leerlo: docs\guia-paso-a-paso.md
echo ============================================================
if not defined CP_SIN_ABRIR start "" explorer "%SALIDA%"
goto :fin

:fin_error
echo.
if not defined CP_SIN_PAUSA pause
exit /b 1

:fin
echo.
if not defined CP_SIN_PAUSA pause
exit /b 0
