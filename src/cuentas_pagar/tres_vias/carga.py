"""Carga y validación de las entradas, antes de cualquier cruce.

1. Cada fila se valida con su modelo. Las inválidas se rechazan con DATOS_INCOMPLETOS,
   indicando archivo y número de fila, y no entran al cruce.
   Se aceptan CSV con `,` o `;`, importes `1234.56` o `1.234,56` y fechas `AAAA-MM-DD`
   o `dd/mm/aaaa` (ver formatos.py). En archivos con `;`, un `1.234` sin coma es
   ambiguo y se rechaza.
2. Después se valida la cardinalidad: si una clave que debe ser única aparece repetida,
   la corrida se detiene. Cruzar con claves duplicadas multiplicaría filas en silencio.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Callable, TypeVar

from pydantic import BaseModel, ValidationError

from ..formatos import FormatoInvalido, leer_csv, leer_decimal, leer_fecha
from .modelos import Encabezado, ExcepcionTV, LineaFactura, LineaOC, Recepcion, Tributo, excepcion

ARCHIVOS = {
    "oc": "ordenes_compra.csv",
    "recepciones": "recepciones.csv",
    "lineas": "facturas_lineas.csv",
    "tributos": "facturas_tributos.csv",  # opcional
}

M = TypeVar("M", bound=BaseModel)


class ErrorCardinalidad(ValueError):
    pass


@dataclass
class Entradas:
    ocs: list[LineaOC] = field(default_factory=list)
    recepciones: list[Recepcion] = field(default_factory=list)
    lineas: list[LineaFactura] = field(default_factory=list)
    tributos: list[Tributo] = field(default_factory=list)
    encabezados: dict[str, Encabezado] = field(default_factory=dict)
    rechazos: list[ExcepcionTV] = field(default_factory=list)


def _normalizar(fila: dict, modelo: type[BaseModel], estilo: str) -> tuple[dict, list[str]]:
    """Convierte importes y fechas en formato argentino antes de validar con el modelo."""
    datos, problemas = dict(fila), []
    for nombre, campo in modelo.model_fields.items():
        valor = datos.get(nombre)
        if not isinstance(valor, str) or not valor.strip():
            continue
        try:
            if campo.annotation is Decimal:
                datos[nombre] = leer_decimal(valor, estilo)
            elif campo.annotation is date:
                datos[nombre] = leer_fecha(valor)
        except FormatoInvalido as exc:
            problemas.append(f"{nombre}: {exc}")
    return datos, problemas


def _cargar(ruta: Path, modelo: type[M]) -> tuple[list[M], list[ExcepcionTV]]:
    validas: list[M] = []
    rechazos: list[ExcepcionTV] = []
    filas, separador = leer_csv(ruta)
    estilo = "ar" if separador == ";" else "auto"
    for n, fila in enumerate(filas, start=2):
        datos, problemas = _normalizar(fila, modelo, estilo)
        detalle = f"Fila rechazada: formato inválido ({'; '.join(problemas)})" if problemas else None
        if detalle is None:
            try:
                validas.append(modelo.model_validate({**datos, "fila": n}))
                continue
            except ValidationError as exc:
                campos = ", ".join(sorted({str(e["loc"][0]) for e in exc.errors() if e["loc"]}))
                detalle = f"Fila rechazada: campos vacíos o inválidos ({campos})"
        linea = fila.get("linea")
        rechazos.append(
            excepcion(
                "DATOS_INCOMPLETOS",
                detalle,
                nro_documento=(fila.get("nro_documento") or "").strip() or None,
                linea=int(linea) if (linea or "").strip().isdigit() else None,
                archivo_origen=ruta.name,
                fila_origen=n,
            )
        )
    return validas, rechazos


def _validar_unicidad(filas: list[M], clave: Callable[[M], tuple], archivo: str, nombre_clave: str) -> None:
    conteo = Counter(clave(f) for f in filas)
    repetidas = {k for k, n in conteo.items() if n > 1}
    if repetidas:
        detalle = "; ".join(
            f"{k} en filas {', '.join(str(f.fila) for f in filas if clave(f) == k)}" for k in sorted(repetidas)
        )
        raise ErrorCardinalidad(f"{archivo}: ({nombre_clave}) debe ser única. Repetida: {detalle}")


def _decimal(valor: str) -> Decimal | None:
    try:
        return leer_decimal(valor) if valor else None
    except FormatoInvalido:
        return None


def leer_encabezados(ruta: Path) -> dict[str, Encabezado]:
    """Encabezados fiscales de la etapa A, por clave de comprobante.

    Si la etapa A tiene la misma clave en varios archivos (duplicados), se toma la
    fila en estado ok: el duplicado de PDF ya lo reporta la etapa A.
    """
    encabezados: dict[str, Encabezado] = {}
    for fila in leer_csv(ruta)[0]:
        clave = fila.get("clave_comprobante") or ""
        if not clave:
            continue
        actual = encabezados.get(clave)
        if actual is not None and actual.estado == "ok":
            continue
        encabezados[clave] = Encabezado(
            clave=clave,
            cuit=fila.get("cuit_emisor", ""),
            fecha=leer_fecha(fila["fecha"]) if fila.get("fecha") else None,
            importe=_decimal(fila.get("importe", "")),
            moneda=fila.get("moneda", ""),
            naturaleza=fila.get("naturaleza", ""),
            estado=fila.get("estado", ""),
            archivo=fila.get("archivo", ""),
        )
    return encabezados


def cargar_entradas(carpeta: Path, facturas_etapa_a: Path) -> Entradas:
    """Lee las entradas de `carpeta` y el facturas.csv de la etapa A. Lanza ErrorCardinalidad."""
    faltan = [n for k, n in ARCHIVOS.items() if k != "tributos" and not (carpeta / n).exists()]
    if faltan:
        raise FileNotFoundError(f"Faltan en {carpeta}: {', '.join(faltan)}")

    e = Entradas()
    e.ocs, r1 = _cargar(carpeta / ARCHIVOS["oc"], LineaOC)
    e.recepciones, r2 = _cargar(carpeta / ARCHIVOS["recepciones"], Recepcion)
    e.lineas, r3 = _cargar(carpeta / ARCHIVOS["lineas"], LineaFactura)
    r4: list[ExcepcionTV] = []
    if (carpeta / ARCHIVOS["tributos"]).exists():
        e.tributos, r4 = _cargar(carpeta / ARCHIVOS["tributos"], Tributo)
    e.rechazos = r1 + r2 + r3 + r4

    _validar_unicidad(e.ocs, lambda f: f.clave, ARCHIVOS["oc"], "nro_oc, linea_oc")
    _validar_unicidad(
        e.recepciones, lambda f: (f.nro_recepcion, f.nro_oc, f.linea_oc), ARCHIVOS["recepciones"], "nro_recepcion, nro_oc, linea_oc"
    )
    _validar_unicidad(e.lineas, lambda f: (f.nro_documento, f.linea), ARCHIVOS["lineas"], "nro_documento, linea")
    # Un documento del ERP corresponde a un solo comprobante fiscal.
    claves_por_doc: dict[str, set[str]] = {}
    for linea in e.lineas:
        claves_por_doc.setdefault(linea.nro_documento, set()).add(linea.clave_comprobante)
    mezclados = sorted(d for d, c in claves_por_doc.items() if len(c) > 1)
    if mezclados:
        raise ErrorCardinalidad(f"{ARCHIVOS['lineas']}: documentos con más de un comprobante: {', '.join(mezclados)}")

    e.encabezados = leer_encabezados(facturas_etapa_a)
    return e
