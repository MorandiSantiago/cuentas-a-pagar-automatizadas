"""Escritura de salidas: facturas.csv, excepciones.csv, tiempos.csv y reporte.xlsx.

Los CSV son el contrato exacto (Decimal como texto, sin pasar por float).
El XLSX es para lectura humana: Excel guarda los números como double.
Los tiempos van a un archivo aparte para que las demás salidas sean idénticas
entre corridas.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .modelos import Excepcion, Factura
from .pipeline import Resultado

COLUMNAS_FACTURAS = list(Factura.model_fields)
COLUMNAS_EXCEPCIONES = list(Excepcion.model_fields)
_ROJO = PatternFill("solid", fgColor="F8D7DA")
COLUMNAS_IMPORTE = (
    "importe", "importe_ars", "precio_factura", "precio_oc", "precio_unitario",
    "total_qr", "total_lineas", "otros_tributos",
)
COLUMNAS_CENTRADAS = (
    "pagina", "pagina_qr", "linea", "linea_oc", "lineas", "fila_origen", "fila_factura", "fila_oc",
    "fecha", "moneda", "estado", "metodo", "severidad",
)
_NEGRITA = Font(bold=True)
_CENTRADO = Alignment(horizontal="center")


def celda_csv(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, Decimal):
        return format(valor, "f")  # nunca notación científica
    if isinstance(valor, date):
        return valor.isoformat()
    return str(valor)


def escribir_csv(ruta: Path, columnas: list[str], filas: list[dict]) -> None:
    with ruta.open("w", encoding="utf-8", newline="") as f:
        escritor = csv.writer(f, lineterminator="\n")
        escritor.writerow(columnas)
        for fila in filas:
            escritor.writerow([celda_csv(fila.get(c)) for c in columnas])


def agregar_hoja(wb: Workbook, titulo: str, columnas: list[str], filas: list[list], marcar_fila=None) -> None:
    ws = wb.create_sheet(titulo)
    ws.append(columnas)
    for celda in ws[1]:
        celda.font = _NEGRITA
    for fila in filas:
        ws.append(fila)
        if marcar_fila and marcar_fila(fila):
            for celda in ws[ws.max_row]:
                celda.fill = _ROJO
    ws.freeze_panes = "A2"
    # Impresión: horizontal, todo el ancho en una página, encabezado repetido.
    ws.page_setup.orientation = "landscape"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = "1:1"
    if filas:
        ws.auto_filter.ref = ws.dimensions
    for i, columna in enumerate(columnas, start=1):
        largo = max([len(str(columna))] + [len(str(f[i - 1])) for f in filas if f[i - 1] is not None])
        tope = 110 if columna == "detalle" else 60
        ws.column_dimensions[get_column_letter(i)].width = min(max(10, largo + 2), tope)
    for nombre in COLUMNAS_IMPORTE:
        if nombre in columnas:
            letra = get_column_letter(columnas.index(nombre) + 1)
            for celda in ws[letra][1:]:
                celda.number_format = "#,##0.00"
    for nombre in COLUMNAS_CENTRADAS:
        if nombre in columnas:
            letra = get_column_letter(columnas.index(nombre) + 1)
            for celda in ws[letra]:
                celda.alignment = _CENTRADO


_MODIFICADO = re.compile(rb"(<dcterms:modified[^>]*>)[^<]*(</dcterms:modified>)")


def reempaquetar_determinista(ruta: Path, momento: datetime) -> None:
    """Fija la fecha de cada entrada del zip y la de modificación del documento.

    openpyxl escribe la hora actual en ambos lugares al guardar; sin esto, dos
    corridas iguales darían archivos distintos.
    """
    with zipfile.ZipFile(ruta) as origen:
        entradas = [(info.filename, origen.read(info.filename)) for info in origen.infolist()]
    sello = momento.strftime("%Y-%m-%dT%H:%M:%SZ").encode()
    entradas = [
        (nombre, _MODIFICADO.sub(rb"\g<1>" + sello + rb"\g<2>", datos) if nombre == "docProps/core.xml" else datos)
        for nombre, datos in entradas
    ]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as destino:
        for nombre, datos in entradas:
            info = zipfile.ZipInfo(nombre, date_time=momento.timetuple()[:6])
            info.compress_type = zipfile.ZIP_DEFLATED
            destino.writestr(info, datos)
    ruta.write_bytes(buffer.getvalue())


def escribir_xlsx(ruta: Path, resultado: Resultado, fecha_proceso: date) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    momento = datetime(fecha_proceso.year, fecha_proceso.month, fecha_proceso.day)
    wb.properties.created = momento
    wb.properties.modified = momento
    wb.properties.creator = "cuentas-pagar"

    resumen = resultado.resumen()
    filas_resumen: list[list] = [
        ["Fecha de proceso", fecha_proceso.isoformat()],
        ["Archivos procesados", resumen["archivos"]],
    ]
    filas_resumen += [[f"Estado: {k}", v] for k, v in resumen["estado"].items()]
    filas_resumen += [[f"Método: {k}", v] for k, v in resumen["metodo"].items()]
    filas_resumen += [[f"Excepción: {k}", v] for k, v in resumen["excepciones"].items()]
    agregar_hoja(wb, "Resumen", ["Indicador", "Valor"], filas_resumen)

    filas_f = [[f.model_dump()[c] for c in COLUMNAS_FACTURAS] for f in resultado.facturas]
    i_estado = COLUMNAS_FACTURAS.index("estado")
    agregar_hoja(wb, "Facturas", COLUMNAS_FACTURAS, filas_f, marcar_fila=lambda fila: fila[i_estado] == "revisar")

    filas_e = [[e.model_dump()[c] for c in COLUMNAS_EXCEPCIONES] for e in resultado.excepciones]
    i_sev = COLUMNAS_EXCEPCIONES.index("severidad")
    agregar_hoja(wb, "Excepciones", COLUMNAS_EXCEPCIONES, filas_e, marcar_fila=lambda fila: fila[i_sev] == "error")

    wb.save(ruta)
    reempaquetar_determinista(ruta, momento)


def escribir_salidas(salida: Path, resultado: Resultado, fecha_proceso: date) -> dict[str, Path]:
    salida.mkdir(parents=True, exist_ok=True)
    rutas = {
        "facturas": salida / "facturas.csv",
        "excepciones": salida / "excepciones.csv",
        "tiempos": salida / "tiempos.csv",
        "reporte": salida / "reporte.xlsx",
    }
    escribir_csv(rutas["facturas"], COLUMNAS_FACTURAS, [f.model_dump() for f in resultado.facturas])
    escribir_csv(rutas["excepciones"], COLUMNAS_EXCEPCIONES, [e.model_dump() for e in resultado.excepciones])
    escribir_csv(
        rutas["tiempos"],
        ["archivo", "segundos"],
        [{"archivo": a, "segundos": f"{s:.3f}"} for a, s in resultado.tiempos.items()],
    )
    escribir_xlsx(rutas["reporte"], resultado, fecha_proceso)
    return rutas
