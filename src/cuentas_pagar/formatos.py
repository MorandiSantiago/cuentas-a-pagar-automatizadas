"""Lectura tolerante de archivos cargados por personas o exportados con configuración argentina.

Lo usan `evaluar`, `plantilla` y `conciliar`:
- CSV con separador `,` o `;` (el de Excel con configuración regional argentina), con o sin BOM.
- XLSX (primera hoja): las celdas numéricas y de fecha se leen con su tipo; las de texto, con
  las mismas reglas que un CSV con `;`.
- Importes `1234.56` o `1.234,56`.
- Fechas `AAAA-MM-DD` o `dd/mm/aaaa`.

Criterio ante la ambigüedad: rechazar antes que adivinar.
"""

from __future__ import annotations

import csv
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal

from .importes import ImporteInvalido, leer_importe_ar

_DECIMAL_PUNTO = re.compile(r"^-?\d+(\.\d+)?$")
_SOLO_MILES = re.compile(r"^-?\d{1,3}(\.\d{3})+$")  # "1.234" o "12.345.678": ¿miles o decimales?
_FECHA_AR = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")

Estilo = Literal["auto", "ar"]


class FormatoInvalido(ValueError):
    pass


def detectar_separador(primera_linea: str) -> str:
    return ";" if primera_linea.count(";") > primera_linea.count(",") else ","


def leer_csv(ruta: Path) -> tuple[list[dict], str]:
    """Filas como dict y el separador detectado (`,` o `;`)."""
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        separador = detectar_separador(f.readline())
        f.seek(0)
        return list(csv.DictReader(f, delimiter=separador)), separador


def _celda_xlsx(valor: object) -> object:
    """Celda de Excel -> str, Decimal o date. Los enteros quedan como texto (pueden ser códigos o CUIT)."""
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return str(valor)
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float):
        return Decimal(repr(valor))  # 0.105 escrito como número en Excel: no es ambiguo
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    return str(valor).strip()


def leer_filas(ruta: Path) -> tuple[list[tuple[int, dict]], Estilo]:
    """(número de fila en la planilla, fila) y el estilo para interpretar números escritos como texto.

    El número de fila es el que ve una persona en Excel o en el editor (encabezado = 1),
    aunque haya filas vacías en el medio.
    """
    if ruta.suffix.lower() == ".xlsx":
        from openpyxl import load_workbook

        wb = load_workbook(ruta, read_only=True, data_only=True)
        try:
            filas = wb.worksheets[0].iter_rows(values_only=True)
            encabezado = [str(c).strip() if c is not None else "" for c in next(filas, ())]
            salida = []
            for n, fila in enumerate(filas, start=2):
                if not any(c is not None and str(c).strip() for c in fila):
                    continue
                salida.append((n, {k: _celda_xlsx(v) for k, v in zip(encabezado, fila) if k}))
            return salida, "ar"
        finally:
            wb.close()
    filas_csv, separador = leer_csv(ruta)
    return list(enumerate(filas_csv, start=2)), ("ar" if separador == ";" else "auto")


def leer_decimal(texto: str, estilo: Estilo = "auto", decimales_max: int = 6) -> Decimal:
    """Convierte un importe escrito a mano o exportado.

    - Con coma: formato argentino (`1.234,56`, `1234,5`).
    - Sin coma: punto decimal (`1234.56`, `0.21`, `59`).
    - estilo="ar" (archivos separados por `;`): un valor sin coma con forma de miles
      (`1.234`) es ambiguo y se rechaza.
    """
    valor = (texto or "").strip()
    if not valor:
        raise FormatoInvalido("vacío")
    if "," in valor:
        try:
            return leer_importe_ar(valor, decimales_max=decimales_max)
        except ImporteInvalido as exc:
            raise FormatoInvalido(str(exc)) from exc
    if estilo == "ar" and _SOLO_MILES.match(valor):
        raise FormatoInvalido(f"ambiguo: {valor!r} puede ser un separador de miles o decimal")
    if _DECIMAL_PUNTO.match(valor):
        try:
            return Decimal(valor)
        except InvalidOperation as exc:
            raise FormatoInvalido(str(exc)) from exc
    try:  # "$ 1234", "ARS 10"
        return leer_importe_ar(valor, decimales_max=decimales_max)
    except ImporteInvalido as exc:
        raise FormatoInvalido(f"no es un número: {valor!r}") from exc


def leer_fecha(texto: str) -> date:
    """`AAAA-MM-DD` o `dd/mm/aaaa`."""
    valor = (texto or "").strip()
    try:
        if m := _FECHA_AR.match(valor):
            dia, mes, anio = (int(x) for x in m.groups())
            return date(anio, mes, dia)
        return date.fromisoformat(valor)
    except ValueError as exc:
        raise FormatoInvalido(f"fecha inválida: {valor!r}") from exc
