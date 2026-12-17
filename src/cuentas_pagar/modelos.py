"""Modelos de datos: lo que trae el QR, el esquema intermedio publicado y las excepciones.

Separación de responsabilidades:
- `DatosQR` valida la *forma* de cada campo según la especificación de ARCA
  (tipos, longitudes, decimales). Si algo no cumple, Pydantic informa todos los
  campos con problemas a la vez.
- Las reglas de *negocio* (dígito verificador, tablas, fecha futura, duplicados,
  cruce con el texto) viven en `validacion.py`.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_SOLO_DIGITOS = re.compile(r"^\d+$")
_FECHA_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _digitos(valor: object, largo_min: int, largo_max: int) -> str:
    """Acepta int o str de dígitos y devuelve str (sin perder ceros a la izquierda)."""
    if isinstance(valor, bool):
        raise ValueError("se esperaba un número, no un booleano")
    texto = str(valor).strip()
    if not _SOLO_DIGITOS.match(texto):
        raise ValueError("debe contener solo dígitos")
    if not largo_min <= len(texto) <= largo_max:
        if largo_min == largo_max:
            raise ValueError(f"debe tener {largo_min} dígitos")
        raise ValueError(f"debe tener entre {largo_min} y {largo_max} dígitos")
    return texto


class DatosQR(BaseModel):
    """JSON del QR fiscal, versión 1 (especificación de ARCA, QRespecificaciones.pdf)."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore", frozen=True)

    ver: Literal[1]
    fecha: date
    cuit: str
    pto_vta: int = Field(alias="ptoVta", ge=1, le=99_999)
    tipo_cmp: int = Field(alias="tipoCmp", ge=1, le=999)
    nro_cmp: int = Field(alias="nroCmp", ge=1, le=99_999_999)
    importe: Decimal = Field(max_digits=15, decimal_places=2)
    moneda: str = Field(min_length=3, max_length=3)
    ctz: Decimal = Field(max_digits=19, decimal_places=6)
    tipo_doc_rec: int | None = Field(default=None, alias="tipoDocRec", ge=0, le=99)
    nro_doc_rec: str | None = Field(default=None, alias="nroDocRec")
    tipo_cod_aut: Literal["E", "A"] = Field(alias="tipoCodAut")
    cod_aut: str = Field(alias="codAut")

    @field_validator("fecha", mode="before")
    @classmethod
    def _fecha_iso(cls, v: object) -> object:
        # Sin esto, Pydantic aceptaría un número como timestamp Unix.
        if not isinstance(v, str) or not _FECHA_ISO.match(v.strip()):
            raise ValueError("debe ser una fecha AAAA-MM-DD")
        return v.strip()

    @field_validator("cuit", mode="before")
    @classmethod
    def _cuit(cls, v: object) -> str:
        return _digitos(v, 11, 11)

    @field_validator("cod_aut", mode="before")
    @classmethod
    def _cod_aut(cls, v: object) -> str:
        return _digitos(v, 14, 14)

    @field_validator("nro_doc_rec", mode="before")
    @classmethod
    def _nro_doc_rec(cls, v: object) -> str | None:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return _digitos(v, 1, 20)

    @field_validator("moneda", mode="before")
    @classmethod
    def _moneda(cls, v: object) -> object:
        return v.strip().upper() if isinstance(v, str) else v


Metodo = Literal["qr", "texto", "ninguno"]
Estado = Literal["ok", "revisar"]
Severidad = Literal["error", "advertencia"]


class Factura(BaseModel):
    """Esquema intermedio publicado: una fila por archivo procesado.

    Es el contrato con la etapa B (control de 3 vías). Ver docs/esquema-facturas.md.
    """

    archivo: str
    sha256: str
    metodo: Metodo
    estado: Estado
    pagina_qr: int | None = None
    clave_comprobante: str | None = None
    cuit_emisor: str | None = None
    tipo_cmp: int | None = None
    tipo_cmp_desc: str | None = None
    letra: str | None = None
    naturaleza: str | None = None
    pto_vta: int | None = None
    nro_cmp: int | None = None
    fecha: date | None = None
    importe: Decimal | None = None
    moneda: str | None = None
    ctz: Decimal | None = None
    importe_ars: Decimal | None = None
    tipo_doc_rec: int | None = None
    nro_doc_rec: str | None = None
    tipo_cod_aut: str | None = None
    cod_aut: str | None = None
    errores: int = 0
    advertencias: int = 0


class Excepcion(BaseModel):
    """Un problema detectado en un archivo, listo para revisión humana."""

    archivo: str
    pagina: int | None = None
    campo: str | None = None
    codigo: str
    severidad: Severidad
    detalle: str


# Catálogo de excepciones: código estable -> (severidad, descripción).
# Un error deja la factura en estado "revisar"; una advertencia solo informa.
CATALOGO: dict[str, tuple[Severidad, str]] = {
    "ARCHIVO_ILEGIBLE": ("error", "El PDF no se pudo abrir."),
    "QR_NO_ENCONTRADO": ("advertencia", "No se encontró un QR fiscal; se intenta leer el texto."),
    "QR_MULTIPLES": ("error", "El PDF tiene más de un QR fiscal distinto."),
    "QR_URL_NO_OFICIAL": ("error", "El QR no apunta a arca.gob.ar ni a afip.gob.ar /fe/qr/: posible fraude."),
    "QR_BASE64_INVALIDO": ("error", "El parámetro p del QR no es Base64 válido."),
    "QR_JSON_INVALIDO": ("error", "El contenido del QR no es un JSON válido."),
    "QR_VERSION_DESCONOCIDA": ("error", "Versión del formato del QR no soportada."),
    "QR_CAMPO_INVALIDO": ("error", "Un campo del QR no cumple la especificación de ARCA."),
    "CUIT_EMISOR_INVALIDO": ("error", "El CUIT del emisor no tiene un dígito verificador válido."),
    "CUIT_RECEPTOR_INVALIDO": ("error", "El CUIT del receptor no tiene un dígito verificador válido."),
    "TIPO_CMP_DESCONOCIDO": ("error", "Tipo de comprobante fuera de la tabla de ARCA."),
    "MONEDA_DESCONOCIDA": ("advertencia", "Código de moneda fuera de la tabla publicada de ARCA."),
    "TIPO_DOC_DESCONOCIDO": ("advertencia", "Tipo de documento del receptor fuera de la tabla de ARCA."),
    "FECHA_FUTURA": ("error", "La fecha de emisión es posterior a la fecha de proceso."),
    "COTIZACION_INCONSISTENTE": ("error", "La cotización no es coherente con la moneda."),
    "IMPORTE_NO_POSITIVO": ("error", "El importe total debe ser mayor que cero."),
    "QR_TEXTO_DISCREPANCIA": ("error", "El QR y el texto del PDF no coinciden: posible adulteración o error de emisión."),
    "SIN_TEXTO_PARA_CRUCE": ("advertencia", "No hay texto legible para cruzar con el QR (por ejemplo, un escaneo)."),
    "TEXTO_INCOMPLETO": ("error", "Sin QR, y el texto no tiene todos los campos obligatorios."),
    "SIN_DATOS": ("error", "Sin QR ni texto legible: requiere carga manual."),
    "DUPLICADO_ARCHIVO": ("error", "El mismo archivo (mismo SHA-256) ya se procesó en este lote."),
    "DUPLICADO_COMPROBANTE": ("error", "El mismo comprobante ya figura en otro archivo del lote."),
    "DUPLICADO_HISTORICO": ("error", "El comprobante ya figura en el histórico de cargas previas."),
}


def nueva_excepcion(
    archivo: str,
    codigo: str,
    detalle: str | None = None,
    *,
    pagina: int | None = None,
    campo: str | None = None,
) -> Excepcion:
    severidad, descripcion = CATALOGO[codigo]
    return Excepcion(
        archivo=archivo,
        pagina=pagina,
        campo=campo,
        codigo=codigo,
        severidad=severidad,
        detalle=detalle or descripcion,
    )
