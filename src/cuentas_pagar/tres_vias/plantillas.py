"""Plantillas vacías para armar las entradas de `conciliar` (una por archivo, en XLSX y CSV).

Se generan a partir de los modelos, así los encabezados nunca quedan desactualizados.
En el XLSX:
- los códigos (CUIT, OC, clave del comprobante) van con formato texto, para que Excel
  no corte ceros ni use notación científica;
- los importes y las cantidades van como número, y las fechas como fecha;
- una hoja "instrucciones" describe cada columna con un ejemplo.
"""

from __future__ import annotations

import csv
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

from ..exportar import reempaquetar_determinista
from .carga import ARCHIVOS
from .modelos import LineaFactura, LineaOC, Recepcion, Tributo

MODELOS = {"oc": LineaOC, "recepciones": Recepcion, "lineas": LineaFactura, "tributos": Tributo}
FECHA_FIJA = datetime(2026, 1, 1)  # para que regenerar las plantillas dé los mismos bytes

# (archivo, columna) -> (descripción, ejemplo)
DESCRIPCIONES: dict[tuple[str, str], tuple[str, str]] = {
    ("oc", "nro_oc"): ("Número de la orden de compra", "OC-00001"),
    ("oc", "linea_oc"): ("Número de línea dentro de la OC", "1"),
    ("oc", "cuit_proveedor"): ("CUIT del proveedor: 11 dígitos, con o sin guiones", "30000000007"),
    ("oc", "material"): ("Código del material o servicio", "MAT-1007"),
    ("oc", "descripcion"): ("Descripción (opcional)", "Disco de corte 115 mm"),
    ("oc", "unidad"): ("Unidad de medida", "UN"),
    ("oc", "cantidad"): ("Cantidad pedida", "59"),
    ("oc", "precio_unitario"): ("Precio unitario NETO de IVA, en la moneda de la OC", "1.774,50"),
    ("oc", "moneda"): ("Código de moneda de ARCA: PES (pesos), DOL (dólar), 060 (euro)", "PES"),
    ("oc", "fecha"): ("Fecha de la OC", "18/04/2026"),
    ("recepciones", "nro_recepcion"): ("Número de la recepción o del remito interno", "REC-00001"),
    ("recepciones", "fecha"): ("Fecha de la recepción", "20/04/2026"),
    ("recepciones", "nro_oc"): ("OC recibida", "OC-00001"),
    ("recepciones", "linea_oc"): ("Línea de la OC recibida", "1"),
    ("recepciones", "cantidad"): ("Cantidad recibida", "59"),
    ("lineas", "nro_documento"): ("Número interno del ERP de la factura cargada (una carga = un documento)", "DOC-00001"),
    ("lineas", "linea"): ("Línea dentro de la factura", "1"),
    ("lineas", "clave_comprobante"): (
        "CUIT emisor-tipo-punto de venta-número, con 11, 3, 5 y 8 dígitos (la misma clave que genera 'procesar')",
        "30000000007-001-00018-00001552",
    ),
    ("lineas", "nro_oc"): ("OC que se factura", "OC-00001"),
    ("lineas", "linea_oc"): ("Línea de la OC que se factura", "1"),
    ("lineas", "material"): ("Código del material (opcional)", "MAT-1007"),
    ("lineas", "cantidad"): ("Cantidad facturada", "59"),
    ("lineas", "precio_unitario"): ("Precio unitario NETO de IVA facturado", "1.774,50"),
    ("lineas", "alicuota_iva"): ("Alícuota de IVA como fracción: 0,21 · 0,105 · 0 (Factura C)", "0,21"),
    ("tributos", "nro_documento"): ("Documento del ERP al que pertenece el tributo", "DOC-00004"),
    ("tributos", "concepto"): ("Percepción IIBB, percepción IVA, impuestos internos…", "Percepción IIBB"),
    ("tributos", "importe"): ("Importe del tributo", "52.097,77"),
}

# Orden de columnas: el de una exportación típica (igual al de los datos de ejemplo)
ORDEN = {
    "oc": ["nro_oc", "linea_oc", "cuit_proveedor", "material", "descripcion", "unidad", "cantidad", "precio_unitario", "moneda", "fecha"],
    "recepciones": ["nro_recepcion", "fecha", "nro_oc", "linea_oc", "cantidad"],
    "lineas": ["nro_documento", "linea", "clave_comprobante", "nro_oc", "linea_oc", "material", "cantidad", "precio_unitario", "alicuota_iva"],
    "tributos": ["nro_documento", "concepto", "importe"],
}


def columnas(clave: str) -> list[str]:
    return ORDEN[clave]


def _formato(clave: str, columna: str) -> str:
    anotacion = MODELOS[clave].model_fields[columna].annotation
    if anotacion is Decimal:
        return "#,##0.00####"
    if anotacion is date:
        return "DD/MM/YYYY"
    if anotacion is int:
        return "0"
    return "@"


def _escribir_xlsx(ruta: Path, clave: str) -> None:
    wb = Workbook()
    wb.properties.created = wb.properties.modified = FECHA_FIJA
    wb.properties.creator = "cuentas-pagar"
    ws = wb.active
    ws.title = Path(ARCHIVOS[clave]).stem
    cols = columnas(clave)
    ws.append(cols)
    modelo = MODELOS[clave]
    for i, col in enumerate(cols, start=1):
        celda = ws.cell(1, i)
        celda.font = Font(bold=True)
        letra = celda.column_letter
        ws.column_dimensions[letra].width = max(14, len(col) + 4, len(DESCRIPCIONES[(clave, col)][1]) + 2)
        formato = _formato(clave, col)
        for fila in range(2, 501):  # formato aplicado de antemano a 500 filas
            ws.cell(fila, i).number_format = formato
    ws.freeze_panes = "A2"

    ayuda = wb.create_sheet("instrucciones")
    ayuda.append([f"Plantilla de {ARCHIVOS[clave].removesuffix('.csv')} para 'conciliar'. Una fila por registro, desde la fila 2 de la primera hoja."])
    ayuda.append(["Importes con coma decimal (1.234,56) o punto (1234.56); fechas dd/mm/aaaa. Las columnas extra se ignoran."])
    ayuda.append([])
    ayuda.append(["Columna", "Obligatoria", "Descripción", "Ejemplo"])
    for celda in ayuda[4]:
        celda.font = Font(bold=True)
    for col in cols:
        obligatoria = "Sí" if modelo.model_fields[col].is_required() else "No"
        descripcion, ejemplo = DESCRIPCIONES[(clave, col)]
        ayuda.append([col, obligatoria, descripcion, ejemplo])
    for letra, ancho in zip("ABCD", (20, 12, 80, 34)):
        ayuda.column_dimensions[letra].width = ancho
    for fila in ayuda.iter_rows(min_row=5):
        fila[2].alignment = Alignment(wrap_text=True)

    wb.save(ruta)
    reempaquetar_determinista(ruta, FECHA_FIJA)


def escribir_plantillas(destino: Path) -> list[Path]:
    """Escribe <archivo>.xlsx y <archivo>.csv (solo encabezado) por cada entrada de conciliar."""
    destino.mkdir(parents=True, exist_ok=True)
    rutas = []
    for clave, nombre in ARCHIVOS.items():
        xlsx = destino / f"{Path(nombre).stem}.xlsx"
        _escribir_xlsx(xlsx, clave)
        csv_ruta = destino / nombre
        with csv_ruta.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f, lineterminator="\n").writerow(columnas(clave))
        rutas += [xlsx, csv_ruta]
    return rutas
