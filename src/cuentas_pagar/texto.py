"""Respaldo por texto: extrae los datos del encabezado con expresiones regulares.

Cubre el diseño de "Comprobantes en línea" de ARCA (y el sintético que lo imita).
Devuelve un dict con las mismas claves que el JSON del QR, así los datos pasan
por el mismo modelo (`DatosQR`) y las mismas reglas de validación.
Otros diseños no están cubiertos: si falta un campo obligatorio, el archivo va
a revisión.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from .cuit import normalizar
from .importes import ImporteInvalido, leer_importe_ar

_CUIT = re.compile(r"CUIT:?\s*(\d{2}-?\d{8}-?\d)")
_PTO_NRO = re.compile(r"Punto de Venta:?\s*(\d{1,5})\s+Comp\.?\s*Nro:?\s*(\d{1,8})", re.IGNORECASE)
_FECHA = re.compile(r"Fecha de Emisi[oó]n:?\s*(\d{2}/\d{2}/\d{4})", re.IGNORECASE)
_COD = re.compile(r"\bCOD\.?\s*(\d{1,3})\b")
_TOTAL = re.compile(r"Importe Total:?\s*([^\n]+)", re.IGNORECASE)
_CAE = re.compile(r"\b(CAEA?)\s*N?[°º]?:?\s*(\d{14})\b")
_MONEDA = re.compile(r"Moneda:?\s*([A-Z0-9]{3})\b")
_COTIZACION = re.compile(r"Cotizaci[oó]n:?\s*(\$?\s*[\d.,]+)", re.IGNORECASE)

OBLIGATORIOS = ("cuit", "tipoCmp", "ptoVta", "nroCmp", "fecha", "importe", "codAut")


@dataclass
class DatosTexto:
    datos: dict = field(default_factory=dict)  # claves del JSON del QR
    faltantes: list[str] = field(default_factory=list)

    @property
    def completo(self) -> bool:
        return not self.faltantes


def extraer(texto: str) -> DatosTexto:
    datos: dict = {"ver": 1}
    problemas: list[str] = []

    cuits = [normalizar(m) for m in _CUIT.findall(texto)]
    if cuits:
        datos["cuit"] = cuits[0]  # el emisor aparece antes que el receptor
    if len(cuits) > 1:
        datos["tipoDocRec"], datos["nroDocRec"] = 80, cuits[1]

    if m := _PTO_NRO.search(texto):
        datos["ptoVta"], datos["nroCmp"] = int(m.group(1)), int(m.group(2))
    if m := _FECHA.search(texto):
        try:
            datos["fecha"] = datetime.strptime(m.group(1), "%d/%m/%Y").date().isoformat()
        except ValueError:
            problemas.append("fecha")
    if m := _COD.search(texto):
        datos["tipoCmp"] = int(m.group(1))

    totales = _TOTAL.findall(texto)
    if totales:
        try:
            datos["importe"] = leer_importe_ar(totales[-1].strip())  # el total está en la última página
        except ImporteInvalido:
            problemas.append("importe")

    if m := _CAE.search(texto):
        datos["tipoCodAut"] = "A" if m.group(1) == "CAEA" else "E"
        datos["codAut"] = m.group(2)

    if m := _MONEDA.search(texto):
        datos["moneda"] = m.group(1)
        if c := _COTIZACION.search(texto):
            try:
                datos["ctz"] = leer_importe_ar(c.group(1), decimales_max=6)
            except ImporteInvalido:
                problemas.append("ctz")
    else:
        datos["moneda"], datos["ctz"] = "PES", 1

    faltantes = [c for c in OBLIGATORIOS if c not in datos]
    faltantes += [p for p in problemas if p not in faltantes]
    if "ctz" not in datos and "ctz" not in faltantes:
        faltantes.append("ctz")
    return DatosTexto(datos=datos, faltantes=faltantes)
