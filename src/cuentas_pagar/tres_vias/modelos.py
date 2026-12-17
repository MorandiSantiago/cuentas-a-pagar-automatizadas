"""Modelos de la etapa B: filas de entrada, tolerancias y catálogo de excepciones.

Convención de precios: todos los precios unitarios (OC y factura) son **netos de IVA**,
en la moneda del documento. En Factura A el neto está discriminado. En Factura C
(monotributo) no hay IVA: el precio es el neto y la alícuota es 0. En Factura B el
ERP debe exportar el neto de la línea; un comprador Responsable Inscripto recibe A o C,
por eso el escenario sintético no incluye B.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..cuit import normalizar

_CLAVE = re.compile(r"^\d{11}-\d{3}-\d{5}-\d{8}$")


class _Fila(BaseModel):
    """Toda fila recuerda su número en el archivo de origen (encabezado = fila 1)."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)
    fila: int


class LineaOC(_Fila):
    nro_oc: str = Field(min_length=1)
    linea_oc: int = Field(ge=1)
    cuit_proveedor: str
    material: str = Field(min_length=1)
    descripcion: str = ""
    unidad: str = Field(min_length=1)
    cantidad: Decimal = Field(gt=0)
    precio_unitario: Decimal = Field(gt=0)
    moneda: str = Field(min_length=3, max_length=3)
    fecha: date

    @field_validator("cuit_proveedor", mode="before")
    @classmethod
    def _cuit(cls, v: object) -> str:
        texto = normalizar(str(v or ""))
        if len(texto) != 11 or not texto.isdigit():
            raise ValueError("debe tener 11 dígitos")
        return texto

    @property
    def clave(self) -> tuple[str, int]:
        return (self.nro_oc, self.linea_oc)


class Recepcion(_Fila):
    nro_recepcion: str = Field(min_length=1)
    fecha: date
    nro_oc: str = Field(min_length=1)
    linea_oc: int = Field(ge=1)
    cantidad: Decimal = Field(gt=0)

    @property
    def clave_oc(self) -> tuple[str, int]:
        return (self.nro_oc, self.linea_oc)


class LineaFactura(_Fila):
    """Línea de factura tal como la exporta el ERP (un documento por cada carga)."""

    nro_documento: str = Field(min_length=1)
    linea: int = Field(ge=1)
    clave_comprobante: str
    nro_oc: str = Field(min_length=1)
    linea_oc: int = Field(ge=1)
    material: str = ""
    cantidad: Decimal = Field(gt=0)
    precio_unitario: Decimal = Field(gt=0)  # neto de IVA
    alicuota_iva: Decimal = Field(ge=0, le=1)  # 0.21, 0.105, 0

    @field_validator("clave_comprobante")
    @classmethod
    def _clave(cls, v: str) -> str:
        if not _CLAVE.match(v):
            raise ValueError("debe ser CUIT-TTT-PPPPP-NNNNNNNN (clave de la etapa A)")
        return v

    @property
    def cuit_emisor(self) -> str:
        return self.clave_comprobante[:11]

    @property
    def clave_oc(self) -> tuple[str, int]:
        return (self.nro_oc, self.linea_oc)


class Tributo(_Fila):
    """Otros tributos del comprobante: percepciones, impuestos internos."""

    nro_documento: str = Field(min_length=1)
    concepto: str = Field(min_length=1)
    importe: Decimal = Field(ge=0)


@dataclass(frozen=True)
class Encabezado:
    """Datos fiscales del comprobante, tomados de facturas.csv (etapa A)."""

    clave: str
    cuit: str
    fecha: date | None
    importe: Decimal | None
    moneda: str
    naturaleza: str
    estado: str
    archivo: str


@dataclass(frozen=True)
class Tolerancias:
    """Precio: una suba se tolera solo si no supera NI el % NI el monto (el criterio más estricto).

    Así no pasa sin control una diferencia chica en % sobre una línea grande, ni
    una diferencia grande en % sobre una línea chica.
    """

    precio_pct: Decimal = Decimal("2")  # % sobre el precio de la OC
    precio_monto: Decimal = Decimal("1000")  # diferencia × cantidad, en la moneda de la OC
    cantidad_pct: Decimal = Decimal("0")  # exceso permitido sobre lo pedido
    total_monto: Decimal = Decimal("0.05")  # redondeo admitido en el total


Severidad = Literal["error", "advertencia"]

CATALOGO: dict[str, tuple[Severidad, str]] = {
    "DATOS_INCOMPLETOS": ("error", "Fila con campos faltantes o inválidos: no entra al cruce."),
    "FACTURA_NO_VALIDADA": ("error", "El comprobante no está validado en la etapa A (falta el PDF o quedó a revisar)."),
    "NC_NO_SOPORTADA": ("error", "Nota de crédito: fuera del alcance de v0.2, requiere tratamiento manual."),
    "FACTURA_DUPLICADA": ("error", "El mismo comprobante fiscal ya se cargó en otro documento."),
    "OC_INEXISTENTE": ("error", "La línea de orden de compra no existe."),
    "PROVEEDOR_DISTINTO": ("error", "El emisor de la factura no es el proveedor de la OC."),
    "MONEDA_DISTINTA": ("error", "La moneda de la factura no es la de la OC (no se convierte por cotización)."),
    "PRECIO_FUERA_TOLERANCIA": ("error", "Precio facturado mayor al de la OC, fuera de tolerancia."),
    "PRECIO_MENOR_OC": ("advertencia", "Precio facturado menor al de la OC."),
    "CANTIDAD_EXCEDE_OC": ("error", "Lo facturado o recibido acumulado supera lo pedido."),
    "RECEPCION_INSUFICIENTE": ("error", "Lo facturado acumulado supera lo recibido."),
    "POSIBLE_DUPLICADO": ("advertencia", "Otro comprobante del mismo proveedor factura la misma línea, cantidad y precio."),
    "TOTAL_NO_CONCILIA": ("error", "Neto + IVA + otros tributos de las líneas no da el total fiscal del QR."),
}


class ExcepcionTV(BaseModel):
    nro_documento: str | None = None
    linea: int | None = None
    codigo: str
    severidad: Severidad
    detalle: str
    archivo_origen: str | None = None
    fila_origen: int | None = None


def excepcion(codigo: str, detalle: str | None = None, **campos) -> ExcepcionTV:
    severidad, descripcion = CATALOGO[codigo]
    return ExcepcionTV(codigo=codigo, severidad=severidad, detalle=detalle or descripcion, **campos)
